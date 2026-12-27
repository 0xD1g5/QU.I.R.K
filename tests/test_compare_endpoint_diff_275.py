"""Phase 275 (COMPARE-03): Compare reports an endpoint change only when both scans
observed the same service and the observed values differ."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.endpoint_diff import changed_endpoint_reasons

H = "h.example"


def _ep(host=H, port=443, protocol="TLS", **kw):
    base = dict(tls_version=None, cipher_suite=None, cert_pubkey_alg=None,
                scan_error=None, service_detail=None, sslyze_fallback=None,
                tls_blocker_reason=None, segment=None)
    base.update(kw)
    return SimpleNamespace(host=host, port=port, protocol=protocol, **base)


def _tls(**kw):
    vals = dict(tls_version="TLSv1.3", cipher_suite="TLS_AES_256_GCM_SHA384",
                cert_pubkey_alg="RSA")
    vals.update(kw)
    return _ep(**vals)


NOT_CHANGES = {
    # sslyze and the stdlib fallback name suites differently, pick a different
    # one, and can be given a different certificate by the same server.
    "sslyze against its fallback": (
        [_tls(cipher_suite="TLS_CHACHA20_POLY1305_SHA256")],
        [_tls(cert_pubkey_alg="ECDSA", sslyze_fallback="no_connectivity")]),
    "key the scanner could not identify": ([_tls(cert_pubkey_alg="Unknown")], [_tls()]),
    # One row per weak certificate, all at the directory server's address.
    "smime population": (
        [_ep(port=389, protocol="SMIME", cert_pubkey_alg="RSA"),
         _ep(port=389, protocol="SMIME", cert_pubkey_alg="ECDSA")],
        [_ep(port=389, protocol="SMIME", cert_pubkey_alg="RSA")]),
    "adcs population": (
        [_ep(port=389, protocol="ADCS", cert_pubkey_alg="RSA"),
         _ep(port=389, protocol="ADCS", cert_pubkey_alg="ECDSA")],
        [_ep(port=389, protocol="ADCS", cert_pubkey_alg="RSA")]),
    "same address in another segment": (
        [_tls(segment="s1"), _tls(segment="s2", tls_version="TLSv1.2")], [_tls(segment="s1")]),
    "tls port refusing plain http": (
        [_ep(protocol="HTTP", tls_version="HTTP/1.0 400 Bad Request")], [_tls()]),
    "fuzz row in one scan": ([_tls(), _ep(protocol="REST_FUZZ")], [_tls()]),
    "row order": ([_tls(), _tls(port=8443, tls_version="TLSv1.2")],
                  [_tls(port=8443, tls_version="TLSv1.2"), _tls()]),
    "port scanned in one scan only": ([_tls(), _tls(port=8443, tls_version="TLSv1.0")], [_tls()]),
    "failed handshake": ([_ep(scan_error="timeout: timed out")], [_tls()]),
    "value not observed": ([_tls(cert_pubkey_alg=None)], [_tls()]),
    "http banner text": ([_ep(port=80, protocol="HTTP", tls_version="HTTP/1.1 200")],
                         [_ep(port=80, protocol="HTTP", tls_version="HTTP/1.1 301")]),
    "container package version": (
        [_ep(port=0, protocol="CONTAINER", cipher_suite="openssl", tls_version="3.0.1")],
        [_ep(port=0, protocol="CONTAINER", cipher_suite="openssl", tls_version="3.0.2")]),
    "jwt signing alg": ([_tls(), _ep(protocol="JWT", cert_pubkey_alg="RS256")],
                        [_tls(), _ep(protocol="JWT", cert_pubkey_alg="ES256")]),
    "kerberos unreachable marker": (
        [_ep(port=88, protocol="KERBEROS", cert_pubkey_alg="kerberos-unreachable")],
        [_ep(port=88, protocol="KERBEROS", cert_pubkey_alg="rc4-hmac")]),
    "pqc probe row in one scan": (
        [_tls(), _ep(tls_version="TLSv1.3", cipher_suite="X25519MLKEM768",
                     service_detail="pqc-hybrid-detected|group=X25519MLKEM768")],
        [_tls()]),
    "broker label beside tls label": (
        [_tls(port=9093), _ep(port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.2")],
        [_tls(port=9093)]),
    "http beside a failed tls row": (
        [_ep(scan_error="mtls: required"), _ep(protocol="HTTP", tls_version="HTTP/1.1 400")],
        [_tls()]),
}


@pytest.mark.parametrize("name", sorted(NOT_CHANGES))
def test_not_a_change(name):
    a, b = NOT_CHANGES[name]
    assert changed_endpoint_reasons(a, b) == []
    assert changed_endpoint_reasons(b, a) == []


CHANGES = {
    "mail server stops offering starttls": (
        [_ep(port=25, protocol="SMTP-STARTTLS", tls_blocker_reason="STARTTLS_NOT_OFFERED")],
        [_ep(port=25, protocol="SMTP-STARTTLS", tls_version="TLSv1.2")],
        "port 25: TLS in one scan, plaintext in the other"),
    "version kept by a failure after the handshake": (
        [_tls(tls_version="TLSv1", scan_error="TIMEOUT: x", sslyze_fallback="error")], [_tls()],
        "port 443: tls_version changed"),
    "same fallback in both scans": (
        [_tls(cipher_suite="A", sslyze_fallback="error")],
        [_tls(cipher_suite="B", sslyze_fallback="unavailable")],
        "port 443: cipher_suite changed"),
    "tls version": ([_tls()], [_tls(tls_version="TLSv1.2")], "port 443: tls_version changed"),
    "all three": ([_tls()], [_tls(tls_version="TLSv1.2", cipher_suite="X", cert_pubkey_alg="ECDSA")],
                  "port 443: tls_version changed, cipher_suite changed, cert_pubkey_alg changed"),
    "hidden behind another row": (
        [_tls(tls_version="TLSv1.2"), _tls(port=8443)], [_tls(), _tls(port=8443)],
        "port 443: tls_version changed"),
    "two ports": ([_tls(), _tls(port=8443)],
                  [_tls(tls_version="TLSv1.2"), _tls(port=8443, cert_pubkey_alg="ECDSA")],
                  "port 443: tls_version changed; port 8443: cert_pubkey_alg changed"),
    "tls replaced by plaintext http": (
        [_ep(protocol="HTTP", tls_version="HTTP/1.1 200")], [_tls()],
        "port 443: TLS in one scan, plaintext in the other"),
    "broker tls replaced by plaintext": (
        [_ep(port=9092, protocol="KAFKA-PLAIN")],
        [_ep(port=9092, protocol="KAFKA-TLS", tls_version="TLSv1.2")],
        "port 9092: TLS in one scan, plaintext in the other"),
    "email": ([_ep(port=25, protocol="SMTP-STARTTLS", tls_version="TLSv1.2")],
              [_ep(port=25, protocol="SMTP-STARTTLS", tls_version="TLSv1.0")],
              "port 25: tls_version changed"),
    "lowercase label": ([_tls(protocol="tls")], [_tls(protocol="tls", tls_version="TLSv1.0")],
                        "port 443: tls_version changed"),
    "cloud certificate, no port": (
        [_ep(host=H, port=0, protocol="AWS", cert_pubkey_alg="EC")],
        [_ep(host=H, port=0, protocol="AWS", cert_pubkey_alg="RSA")],
        "cert_pubkey_alg changed"),
}


@pytest.mark.parametrize("name", sorted(CHANGES))
def test_real_change_is_reported(name):
    a, b, reason = CHANGES[name]
    assert changed_endpoint_reasons(a, b) == [(H, reason)]
    assert changed_endpoint_reasons(b, a) == [(H, reason)]


def test_host_in_one_scan_only_is_not_changed():
    assert changed_endpoint_reasons([_tls(host="a.example")], [_tls(host="b.example")]) == []


def test_compare_route_uses_the_rule(tmp_path, monkeypatch):
    """End to end: a --fuzz scan against a plain one, then a real downgrade."""
    from quirk.db import get_session, init_db
    from quirk.models import CryptoEndpoint
    from tests.test_rest_fuzz_surfaces_271 import _client

    for var in ("QUIRK_CONFIG_PATH", "QUIRK_API_TOKEN", "QUIRK_DB_PATH"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    path = str(tmp_path / "c.db")
    init_db(path)
    runs = ["2026-12-01T09:00:00", "2026-12-02T09:00:00", "2026-12-03T09:00:00"]

    def row(run, **kw):
        return CryptoEndpoint(host=H, port=443, scan_run_id=run,
                              scanned_at=datetime.fromisoformat(run), **kw)

    tls = dict(protocol="TLS", tls_version="TLSv1.3", cert_pubkey_alg="ECDSA")
    with get_session(path) as s:
        s.add(row(runs[0], **tls))
        s.add(row(runs[1], **tls))
        s.add(row(runs[1], protocol="REST_FUZZ", service_detail="hsts_missing"))
        s.add(row(runs[2], **{**tls, "tls_version": "TLSv1.2"}))
    client = _client(path)
    client = client[0] if isinstance(client, tuple) else client

    def changed(a, b):
        resp = client.get("/api/compare", params={"a": a, "b": b})
        assert resp.status_code == 200, resp.text
        return resp.json()["changed_endpoints"]

    assert changed(runs[1], runs[0]) == []
    assert changed(runs[2], runs[1]) == [
        {"host": H, "reason": "port 443: tls_version changed"}]


def test_many_tls_ports_on_one_host_is_not_quadratic():
    """20,000 ports took 8 s when every port rescanned the host's services."""
    import time

    rows = [_tls(port=p) for p in range(1, 20001)]
    start = time.perf_counter()
    assert changed_endpoint_reasons(rows, rows) == []
    assert time.perf_counter() - start < 3
