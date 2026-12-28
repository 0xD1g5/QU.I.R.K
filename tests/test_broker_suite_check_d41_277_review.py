"""Phase 277 review D-41: ``broker_suite_check = clean`` needs all four cipher commands.

3ba86a86 judged only the TLS 1.2 and 1.3 suites, so a port that still accepted a weak
suite on TLS 1.0 or 1.1, a TLS 1.0-only server, or a Redis whose handshake version the
enumeration never saw accepted could read ``clean`` and close the finding.

The sslyze result is stubbed for the cases that need a different suite list per version
(one OpenSSL server context cannot offer a weak suite on TLS 1.0 only). Real loopback
peers cover a TLS 1.0-only server and a server that offers TLS 1.0 to 1.3.
"""
from __future__ import annotations

import ssl
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import quirk.scanner.broker_scanner as bs
from quirk.models import CryptoEndpoint
from tests.broker_tls_helpers import TlsPeer

OK = bs.ScanCommandAttemptStatusEnum.COMPLETED
ERR = bs.ScanCommandAttemptStatusEnum.ERROR
STRONG12 = "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"
STRONG13 = "TLS_AES_256_GCM_SHA384"
WEAK = "TLS_RSA_WITH_AES_128_CBC_SHA"
ATTRS = {"1.0": "tls_1_0_cipher_suites", "1.1": "tls_1_1_cipher_suites",
         "1.2": "tls_1_2_cipher_suites", "1.3": "tls_1_3_cipher_suites"}


def _attempt(names, status=OK):
    a = MagicMock()
    a.status = status
    a.result.accepted_cipher_suites = [SimpleNamespace(cipher_suite=SimpleNamespace(name=n)) for n in names]
    return a


def _fake_scanner(monkeypatch, versions, *, requested=None):
    """``versions``: {"1.0": names | (names, status), ...}; absent = the attribute is None."""
    result = MagicMock()
    result.scan_status = bs.ServerScanStatusEnum.COMPLETED
    scan = SimpleNamespace(certificate_info=MagicMock(status=ERR))
    for key, attr in ATTRS.items():
        spec = versions.get(key)
        if spec is None:
            setattr(scan, attr, None)
        elif isinstance(spec, tuple):
            setattr(scan, attr, _attempt(*spec))
        else:
            setattr(scan, attr, _attempt(spec))
    result.scan_result = scan
    scanner = MagicMock()

    def queue(reqs):
        if requested is not None:
            requested.extend(reqs[0].scan_commands)

    scanner.queue_scans.side_effect = queue
    scanner.get_results.side_effect = lambda: iter([result])
    monkeypatch.setattr(bs, "SslyzeScanner", MagicMock(return_value=scanner))


def _row(monkeypatch, versions, **kw):
    _fake_scanner(monkeypatch, versions, **kw)
    return bs._scan_one_sslyze_broker("127.0.0.1", 9093, 2)


FULL_CLEAN = {"1.0": [], "1.1": [], "1.2": [STRONG12], "1.3": [STRONG13]}


def test_the_enumeration_requests_all_four_cipher_commands(monkeypatch):
    requested = []
    _row(monkeypatch, FULL_CLEAN, requested=requested)
    names = {c.name for c in requested}
    assert {"TLS_1_0_CIPHER_SUITES", "TLS_1_1_CIPHER_SUITES",
            "TLS_1_2_CIPHER_SUITES", "TLS_1_3_CIPHER_SUITES"} <= names


def test_all_four_finished_nothing_flagged_is_clean(monkeypatch):
    assert _row(monkeypatch, FULL_CLEAN).broker_suite_check == "clean"


def test_a_weak_suite_only_on_tls10_beside_a_clean_tls12_is_weak(monkeypatch):
    ep = _row(monkeypatch, {**FULL_CLEAN, "1.0": [WEAK]})
    assert ep.broker_suite_check == "weak"


def test_a_weak_suite_only_on_tls11_is_weak(monkeypatch):
    assert _row(monkeypatch, {**FULL_CLEAN, "1.1": [WEAK]}).broker_suite_check == "weak"


def test_a_weak_suite_is_weak_even_when_another_command_did_not_finish(monkeypatch):
    ep = _row(monkeypatch, {**FULL_CLEAN, "1.0": [WEAK], "1.2": ([], ERR)})
    assert ep.broker_suite_check == "weak"


@pytest.mark.parametrize("version", ["1.0", "1.1", "1.2", "1.3"])
def test_a_command_that_did_not_finish_leaves_the_verdict_null(monkeypatch, version):
    ep = _row(monkeypatch, {**FULL_CLEAN, version: ([], ERR)})
    assert ep.broker_suite_check is None


@pytest.mark.parametrize("version", ["1.0", "1.1"])
def test_an_old_command_that_was_not_answered_at_all_leaves_the_verdict_null(monkeypatch, version):
    versions = {k: v for k, v in FULL_CLEAN.items() if k != version}
    assert _row(monkeypatch, versions).broker_suite_check is None


def test_no_accepted_suite_in_any_version_is_not_clean(monkeypatch):
    versions = {"1.0": [], "1.1": [], "1.2": [], "1.3": []}
    assert _row(monkeypatch, versions).broker_suite_check is None


def test_the_old_versions_never_reach_the_stored_row(monkeypatch):
    """A server offering TLS 1.0 to 1.3: the row equals the one the 1.2/1.3 commands alone gave."""
    full = {"1.0": [WEAK, "TLS_RSA_WITH_3DES_EDE_CBC_SHA"], "1.1": [WEAK], "1.2": [STRONG12, WEAK], "1.3": [STRONG13]}
    new = _row(monkeypatch, full)
    old = _row(monkeypatch, {"1.2": full["1.2"], "1.3": full["1.3"]})
    cols = [c.name for c in CryptoEndpoint.__table__.columns if c.name not in ("id", "broker_suite_check")]
    assert {c: getattr(new, c) for c in cols} == {c: getattr(old, c) for c in cols}
    assert new._enumerated is True and old._enumerated is True
    assert (new.tls_version, new.cipher_suite) == ("TLSv1.3", STRONG13)


def test_a_tls10_only_server_has_no_stored_version_and_no_clean_verdict(monkeypatch):
    """The bare row WR-01 relies on: no version, and not clean (nothing on 1.2/1.3)."""
    ep = _row(monkeypatch, {"1.0": [STRONG12], "1.1": [], "1.2": [], "1.3": []})
    assert ep.tls_version is None and ep.cipher_suite is None
    assert ep.broker_suite_check == "clean"  # it accepted a suite and none is flagged ...
    assert ep._accepted_versions == {"TLSv1.0"}  # ... but only a TLS 1.0 handshake may use it


# --------------------------------------------------------------------------
# Redis: the handshake's version must be among the versions found accepted
# --------------------------------------------------------------------------
def _redis_row(version="TLSv1.3"):
    ep = CryptoEndpoint(host="127.0.0.1", port=6380, protocol="REDIS-TLS", tls_version=version)
    ep._family_confirmed = True
    return ep


@pytest.mark.parametrize("handshake,accepted,expected", [
    ("TLSv1.3", {"TLSv1.3"}, "clean"),
    ("TLSv1.2", {"TLSv1.2", "TLSv1.3"}, "clean"),
    ("TLSv1", {"TLSv1.0"}, "clean"),          # ssl names TLS 1.0 "TLSv1"
    ("TLSv1.2", {"TLSv1.3"}, None),            # the handshake's version was not seen accepted
    ("TLSv1.3", {"TLSv1.0", "TLSv1.2"}, None),
])
def test_redis_verdict_needs_the_handshake_version_among_the_accepted(monkeypatch, handshake, accepted, expected):
    enumerated = CryptoEndpoint(host="127.0.0.1", port=6380, protocol="KAFKA-TLS", broker_suite_check="clean")
    enumerated._accepted_versions = accepted
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", lambda *a, **k: enumerated)
    ep = _redis_row(handshake)
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.broker_suite_check == expected


def test_redis_weak_verdict_is_kept_whatever_the_handshake_version(monkeypatch):
    enumerated = CryptoEndpoint(host="127.0.0.1", port=6380, protocol="KAFKA-TLS", broker_suite_check="weak")
    enumerated._accepted_versions = {"TLSv1.0"}
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", lambda *a, **k: enumerated)
    ep = _redis_row("TLSv1.3")
    bs._redis_suite_check(ep, "127.0.0.1", 6380, 2)
    assert ep.broker_suite_check == "weak"


# --------------------------------------------------------------------------
# real loopback peers
# --------------------------------------------------------------------------
V = ssl.TLSVersion


def test_real_tls10_only_server_with_a_weak_suite_is_weak():
    with TlsPeer("redis", min_version=V.TLSv1, max_version=V.TLSv1, ciphers="AES128-SHA:@SECLEVEL=0") as p:
        ep = bs._scan_one_sslyze_broker(p.host, p.port, 5)
    assert ep.tls_version is None
    assert ep.broker_suite_check == "weak"


def test_real_server_offering_tls10_to_tls13_stores_the_same_row_as_before(monkeypatch):
    with TlsPeer("redis", min_version=V.TLSv1, max_version=V.TLSv1_3,
                 ciphers="ECDHE-RSA-AES256-GCM-SHA384:AES128-SHA:@SECLEVEL=0") as p:
        ep = bs._scan_one_sslyze_broker(p.host, p.port, 5)
    assert ep.tls_version == "TLSv1.3" and ep.cipher_suite in {
        "TLS_AES_256_GCM_SHA384", "TLS_AES_128_GCM_SHA256", "TLS_CHACHA20_POLY1305_SHA256"}
    assert ep._enumerated is True
    assert ep.broker_suite_check == "weak"
