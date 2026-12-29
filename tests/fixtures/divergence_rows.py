"""Phase 236 (XSURF-13, D-07): one CryptoEndpoint row set per finding family.

``FAMILY_ROWS`` maps a family name to a zero-arg builder returning the rows
that family contributes. The behaviour gate in
``tests/test_severity_divergence_behaviour.py`` runs the report deriver and the
dashboard deriver over each family on its own, so a residual severity
divergence is attributable to exactly one family.

Rules:
  * every family uses its own host and its own ids, and contains only its own
    rows (no shared healthy rows);
  * a family may hold more than one row when the finding only arises from a
    cross-endpoint pass (``_postprocess_findings`` rewrites findings using
    sibling rows on the same host:port);
  * naive datetimes only, no Python 3.12+ APIs (CI runs 3.11).
"""
from __future__ import annotations

import datetime
import itertools
import json
from typing import Callable, Dict, List

from quirk.models import CryptoEndpoint

_PAST = datetime.datetime(2020, 1, 1)
_FUTURE = datetime.datetime(2035, 1, 1)
_NOW = datetime.datetime(2026, 10, 15, 12, 0, 0)

_ids = itertools.count(1000)
_hosts = itertools.count(1)


def _ep(host: str, **kw) -> CryptoEndpoint:
    base = dict(id=next(_ids), host=host, port=443, protocol="TLS",
                scanned_at=_NOW)
    base.update(kw)
    return CryptoEndpoint(**base)


def _tls(host: str, **kw) -> CryptoEndpoint:
    """A TLS row healthy in every respect except what ``kw`` overrides."""
    base = dict(
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
        cert_not_before=_PAST, cert_not_after=_FUTURE,
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        chain_verified=True,
    )
    base.update(kw)
    return _ep(host, **base)


def _fam_host(n: int) -> str:
    return "10.236.%d.1" % n


def _legacy_max_tls10():
    return [_tls(_fam_host(1), tls_version="TLSv1",
                 tls_supported_versions="TLSv1")]


def _legacy_max_sslv3():
    return [_tls(_fam_host(2), tls_version="SSLv3",
                 tls_supported_versions="SSLv3", tls_weak_ciphers_present=True)]


def _legacy_offered_with_tls12():
    return [_tls(_fam_host(3), tls_version="TLSv1.2",
                 tls_supported_versions="TLSv1.2,TLSv1.1")]


def _weak_cipher():
    return [_tls(_fam_host(4), tls_weak_ciphers_present=True)]


def _ecdsa_192():
    return [_tls(_fam_host(5), cert_pubkey_alg="ECDSA", cert_pubkey_size=192)]


def _rsa_1024():
    return [_tls(_fam_host(6), cert_pubkey_alg="RSA", cert_pubkey_size=1024)]


def _cert_expired():
    return [_tls(_fam_host(7), cert_not_after=_PAST)]


def _cert_near_expiry():
    return [_tls(_fam_host(8), cert_not_after=datetime.datetime.now()
                 + datetime.timedelta(days=10))]


def _tls_untrusted_ca():
    return [_tls(_fam_host(9), chain_verified=False)]


def _tls_self_signed():
    return [_tls(_fam_host(10), cert_subject="CN=self", cert_issuer="CN=self")]


def _container(host: str, pkg: str, version: str, **kw):
    return [_ep(host, port=0, protocol="CONTAINER", cipher_suite=pkg,
                tls_version=version, **kw)]


def _container_openssl_111():
    return _container(_fam_host(11), "openssl", "1.1.1w")


def _container_openssl_102():
    return _container(_fam_host(12), "openssl", "1.0.2u")


def _container_pycrypto_old():
    return _container(_fam_host(13), "cryptography", "2.9.2")


def _container_scan_error():
    return _container(_fam_host(14), "", "", scan_error="syft failed")


def _kerberos_rc4():
    return [_ep(_fam_host(15), port=88, protocol="KERBEROS",
                service_detail="etype:23:rc4-hmac:HIGH")]


def _dnssec_none():
    return [_ep(_fam_host(16), port=53, protocol="DNSSEC",
                cert_pubkey_alg="NONE", service_detail="no DNSKEY")]


def _dnssec_nsec():
    return [_ep(_fam_host(17), port=53, protocol="DNSSEC",
                cert_pubkey_alg="NSEC", service_detail="nsec")]


def _email_weak():
    return [_ep(_fam_host(18), port=465, protocol="SMTPS",
                tls_version="TLSv1.2",
                cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA")]


def _broker():
    return [_ep(_fam_host(19), port=9092, protocol="KAFKA-PLAIN")]


def _broker_tls_weak():
    return [_ep(_fam_host(20), port=9093, protocol="KAFKA-TLS",
                tls_version="TLSv1.2",
                cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA")]


def _plaintext_amqp():
    return [_ep(_fam_host(21), port=5672, protocol="AMQP-PLAIN")]


def _plaintext_redis():
    # Phase 277 DETECT-16: +PONG, the server answered without a password, which
    # keeps the title "Plaintext Redis listener (no auth)".
    return [_ep(_fam_host(22), port=6379, protocol="REDIS-PLAIN",
                service_detail="REDIS-PLAIN:6379:PONG")]


def _plaintext_redis_noauth():
    # Phase 277 DETECT-16: the server answered -NOAUTH (it asks for a password).
    return [_ep(_fam_host(22) + "0", port=6379, protocol="REDIS-PLAIN",
                service_detail="REDIS-PLAIN:6379:NOAUTH")]


def _plaintext_redis_unknown():
    # Phase 277 DETECT-16: an unrecognised third part reads as "not recorded".
    return [_ep(_fam_host(22) + "1", port=6379, protocol="REDIS-PLAIN",
                service_detail="REDIS-PLAIN:6379:junk")]


def _codesign():
    return [_ep(_fam_host(23), port=0, protocol="CODE_SIGNING",
                cert_subject="CN=Signer", cert_issuer="CN=Real CA",
                cert_pubkey_alg="RSA", cert_pubkey_size=4096,
                cert_not_before=_PAST, cert_not_after=_PAST,
                codesign_scan_json='{"reasons": ["expired"]}')]


def _codesign_weak_alg():
    return [_ep(_fam_host(24), port=0, protocol="CODE_SIGNING",
                cert_subject="CN=Signer2", cert_issuer="CN=Real CA",
                cert_pubkey_alg="RSA", cert_pubkey_size=1024,
                cert_not_before=_PAST, cert_not_after=_FUTURE,
                codesign_scan_json='{"reasons": ["weak-rsa-key"]}')]


def _saml():
    return [_ep(_fam_host(25), port=8080, protocol="SAML",
                cert_pubkey_alg="RSA", cert_pubkey_size=1024,
                service_detail="urn:mh-saml-idp|use=signing|serial=0a1b")]


def _saml_weak_encryption():
    return [_ep(_fam_host(26), port=8080, protocol="SAML",
                cert_pubkey_alg="RSA", cert_pubkey_size=1024,
                service_detail="urn:mh-saml-idp|use=encryption|serial=0c2d")]


def _saml_sha1():
    return [_ep(_fam_host(27), port=8080, protocol="SAML",
                cert_pubkey_alg="SHA1", service_detail="urn:mh-saml-idp")]


def _saml_oidc_rs256():
    return [_ep(_fam_host(28), port=8080, protocol="SAML",
                cert_pubkey_alg="RS256", service_detail="oidc-jwks")]


def _plaintext_http():
    return [_ep(_fam_host(29), port=80, protocol="HTTP")]


def _http_on_tls_port():
    return [_ep(_fam_host(30), port=443, protocol="HTTP")]


def _http_on_tls_port_with_mtls_pair():
    host = _fam_host(31)
    return [
        _ep(host, port=443, protocol="HTTP"),
        _ep(host, port=443, protocol="TLS", tls_blocker_reason="MTLS_REQUIRED"),
    ]


def _http_on_tls_port_with_mtls_pair_tls_first():
    """256 review CR-01: the same pair with the TLS row first. The rewrite
    must not depend on row order (SQLite rowid order on the dashboard, merge
    order in the report)."""
    host = _fam_host(99)
    return [
        _ep(host, port=443, protocol="TLS", tls_blocker_reason="MTLS_REQUIRED"),
        _ep(host, port=443, protocol="HTTP"),
    ]


def _http_on_tls_port_with_mtls_handshake_pair():
    """256 review WR-01: the pair whose TLS row is the handshake variant
    (scan_error MTLS_REQUIRED). Its own INFO and the rewritten HTTP INFO
    carried different recommendations, so the report kept two."""
    host = _fam_host(109)
    return [
        _ep(host, port=443, protocol="HTTP"),
        _ep(host, port=443, protocol="TLS",
            scan_error="MTLS_REQUIRED: tlsv13 alert certificate required",
            tls_blocker_reason="MTLS_REQUIRED"),
    ]


def _jwks_verify_disabled():
    return [_ep(_fam_host(32), port=443, protocol="ADVISORY",
                service_detail="JWKS/verify-disabled")]


def _bearer_unsigned():
    return [_ep(_fam_host(33), port=0, protocol="BEARER_TOKEN",
                cert_pubkey_alg="none", service_detail="bearer")]


def _tls_scan_error_with_fields():
    """The _scan_one_fallback shape: tls_version is set at the handshake and
    a later step sets scan_error (review WR-02, 236-VERIFICATION gap 1).
    Phase 256 D-17 (AGREE-05): a post-handshake failure keeps its observed
    findings (legacy version, self-signed, key) on both surfaces, plus one
    MEDIUM "TLS capability enumeration incomplete" carrying the error."""
    return [_tls(_fam_host(34), tls_version="TLSv1",
                 tls_supported_versions=None,
                 cert_subject="CN=legacy-device", cert_issuer="CN=legacy-device",
                 scan_error="TLS_ERROR: certificate parse failed after handshake",
                 tls_blocker_reason="TLS_ERROR")]


def _http_scan_error():
    """Same guard asymmetry on the HTTP block; the report emits INFO."""
    return [_ep(_fam_host(35), port=80, protocol="HTTP",
                scan_error="TIMEOUT: read timed out")]


def _legacy_inconsistent_max():
    return [_tls(_fam_host(36), tls_version="TLSv1",
                 tls_supported_versions="TLSv1,TLSv1.2")]


def _legacy_supported_only():
    # Both surfaces give LOW today (review WR-07, filed not fixed).
    return [_tls(_fam_host(37), tls_version=None,
                 tls_supported_versions="TLSv1,TLSv1.1")]


def _ecdsa_256():
    return [_tls(_fam_host(38), cert_pubkey_alg="ECDSA", cert_pubkey_size=256)]


def _rsa_2048():
    return [_tls(_fam_host(39), cert_pubkey_alg="RSA", cert_pubkey_size=2048)]


def _cert_sha1_leaf():
    # Phase 238 D-18: CA-issued leaf (_tls defaults: issuer "CN=Real CA" !=
    # subject "CN=ok.example") -> HIGH weak signature hash on both surfaces.
    return [_tls(_fam_host(44), cert_sig_alg="sha1",
                 cert_subject="CN=ok.example", cert_issuer="CN=Real CA")]


def _cert_sha1_self_signed():
    # Phase 238 D-18: self-signed leaf -> LOW weak signature hash plus the
    # HIGH self-signed finding on both surfaces.
    return [_tls(_fam_host(45), cert_sig_alg="sha1",
                 cert_subject="CN=s", cert_issuer="CN=s")]


def _rsa_size_0():
    # Phase 238 D-20: size 0 is undetermined, never undersized, on both surfaces.
    return [_tls(_fam_host(46), cert_pubkey_alg="RSA", cert_pubkey_size=0)]


def _rsa_pss_1024():
    # Phase 238 D-20: RSA-PSS below 2048 bits is undersized on both surfaces.
    return [_tls(_fam_host(47), cert_pubkey_alg="RSA-PSS", cert_pubkey_size=1024)]


def _rsa_pss_2048():
    # Phase 277 D-13/D-14: an id-RSASSA-PSS key at 2048 bits raises the same
    # quantum-vulnerable RSA MEDIUM as an RSA key of that size, on both surfaces.
    return [_tls(_fam_host(147), cert_pubkey_alg="RSA-PSS", cert_pubkey_size=2048)]


# Phase 238 IDENT-05 (D-05): one family per JWKS key rule. Each is a single
# JWT row shaped like jwt_scanner's: the JWK the target publishes in
# jwt_scan_json, its alg (or kty) in cert_pubkey_alg and its size in bits.
def _jwks_row(n: int, body: dict, bits) -> CryptoEndpoint:
    return _ep(_fam_host(n), port=443, protocol="JWT",
               cert_pubkey_alg=body.get("alg") or body["kty"],
               cert_pubkey_size=bits, jwt_scan_json=json.dumps(body),
               service_detail="/.well-known/jwks.json")


def _jwks_alg_none() -> List[CryptoEndpoint]:
    return [_jwks_row(40, {"kty": "oct", "alg": "none", "kid": "k40"}, None)]


def _jwks_secret_material() -> List[CryptoEndpoint]:
    return [_jwks_row(41, {"kty": "oct", "alg": "HS256", "kid": "k41",
                           "secret_material_present": True}, 128)]


def _jwks_hmac_no_material() -> List[CryptoEndpoint]:
    return [_jwks_row(42, {"kty": "oct", "alg": "HS256", "kid": "k42"}, None)]


def _jwks_rsa_1024() -> List[CryptoEndpoint]:
    return [_jwks_row(43, {"kty": "RSA", "alg": "RS256", "kid": "k43"}, 1024)]


# ---------------------------------------------------------------------------
# Phase 256-01 (AGREE-04, AGREE-07): one family per finding title site below
# HIGH that no family emitted at 3ff660dc, and one per row shape a later 256
# plan changes. Every row is copied from the scanner emit site named in its
# comment; no field is invented. Hosts 48 onwards.
# ---------------------------------------------------------------------------

# (a) Previously uncovered report title sites.
def _codesign_expiring_90d():
    # findings_evaluator.py:1452 reads codesign_scan_json reasons.
    return [_ep(_fam_host(48), port=0, protocol="CODE_SIGNING",
                cert_subject="CN=Signer3", cert_issuer="CN=Real CA",
                cert_pubkey_alg="RSA", cert_pubkey_size=4096,
                cert_not_before=_PAST,
                cert_not_after=datetime.datetime.now()
                + datetime.timedelta(days=30),
                codesign_scan_json='{"reasons": ["approaching-expiry"]}')]


def _container_crypto_lib():
    return _container(_fam_host(49), "gnutls", "3.7.9")


def _container_qv_crypto_lib():
    # A supported OpenSSL release: not in _OPENSSL_EOL, so the LOW
    # quantum-vulnerable library finding.
    return _container(_fam_host(50), "openssl", "3.3.2")


def _container_python_cryptography_old():
    return _container(_fam_host(51), "cryptography", "39.0.1")


def _container_libgcrypt_old():
    return _container(_fam_host(52), "libgcrypt20", "1.8.8")


def _container_pyopenssl_old():
    return _container(_fam_host(53), "pyopenssl", "19.1.0")


def _tls_legacy_suites():
    return [_tls(_fam_host(54), tls_version="TLSv1.2",
                 tls_supported_versions="TLSv1.2",
                 tls_legacy_suites_present=True)]


def _email_non_pfs():
    # email_scanner.py:234 sets tls_pfs_supported; the MEDIUM branch needs a
    # non-RSA-kex cipher below TLS 1.3 with pfs False.
    return [_ep(_fam_host(55), port=465, protocol="SMTPS",
                tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256",
                tls_pfs_supported=False)]


def _smtp_starttls_downgrade():
    return [_ep(_fam_host(56), port=25, protocol="SMTP-STARTTLS",
                tls_version="TLSv1.3",
                cipher_suite="TLS_AES_256_GCM_SHA384",
                tls_pfs_supported=True)]


def _starttls_not_offered():
    # Phase 265 D-02: the 265-01 STARTTLS_NOT_OFFERED row (no scan_error, no
    # tls_version). Both surfaces raise one HIGH through the shared partition.
    return [_ep(_fam_host(126), port=110, protocol="POP3-STARTTLS",
                tls_blocker_reason="STARTTLS_NOT_OFFERED")]


def _ssh_classical_kex():
    # ssh_scanner.py:67 stores ssh-audit output; kex read through
    # cbom.builder._extract_ssh_algorithms.
    audit = {
        "kex": [{"algorithm": "curve25519-sha256"},
                {"algorithm": "diffie-hellman-group14-sha256"}],
        "key": [{"algorithm": "ssh-ed25519"}],
        "enc": [{"algorithm": "chacha20-poly1305@openssh.com"}],
        "mac": [{"algorithm": "hmac-sha2-256"}],
    }
    return [_ep(_fam_host(57), port=22, protocol="SSH", cipher_suite="SSH",
                ssh_audit_json=json.dumps(audit))]


def _source_scan_error():
    # source_scanner.py:207-215 _error_row.
    return [_ep("repo-58", port=0, protocol="SOURCE",
                scan_error="TIMEOUT: semgrep exceeded the time budget",
                scan_error_category="timeout")]


def _tls_handshake_failed():
    # tls_scanner.py:962-963 (tls_blocker_reason = category, scan_error =
    # "{cat}: {msg}"), with observed self-signed certificate fields so a
    # fall-through past the scan-error guard would raise a HIGH.
    return [_ep(_fam_host(59), protocol="TLS", tls_version=None,
                cert_subject="CN=blocked-device", cert_issuer="CN=blocked-device",
                cert_pubkey_alg="ECDSA", cert_pubkey_size=256,
                cert_not_before=_PAST, cert_not_after=_FUTURE,
                tls_blocker_reason="TLS_HANDSHAKE_FAILED",
                scan_error="TLS_HANDSHAKE_FAILED: [SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] "
                           "sslv3 alert handshake failure")]


def _unknown_open_service():
    # run_scan.py:3715-3717; fingerprint.py OPEN_NOT_TLS.
    return [_ep(_fam_host(60), port=8888, protocol="UNKNOWN",
                service_detail="OPEN_NOT_TLS", tls_version="OPEN_NOT_TLS")]


# (b) Kerberos, kerberos_scanner.py:1309-1321 (etype rows) and :943-952
# (unrecognised-reply error row). Stored tokens are the scanner map values at
# 3ff660dc (KERBEROS_ETYPE_MAP :189-197).
def _krb(n: int, *etypes):
    return [_ep(_fam_host(n), port=88, protocol="KERBEROS",
                cert_pubkey_alg=name,
                service_detail="etype:%d:%s:%s" % (eid, name, sev))
            for eid, name, sev in etypes]


def _kerberos_des_crc():
    return _krb(61, (1, "des-cbc-crc", "CRITICAL"))


def _kerberos_des_md5():
    return _krb(62, (3, "des-cbc-md5", "CRITICAL"))


def _kerberos_aes128():
    # The pre-A-01 stored shape: etype 17 carries HIGH.
    return _krb(63, (17, "aes128-cts-hmac-sha1-96", "HIGH"))


def _kerberos_aes256_only():
    return _krb(64, (18, "aes256-cts-hmac-sha1-96", "SAFE"),
                (20, "aes256-cts-hmac-sha384-192", "SAFE"))


def _kerberos_mixed():
    return _krb(65, (18, "aes256-cts-hmac-sha1-96", "SAFE"),
                (17, "aes128-cts-hmac-sha1-96", "HIGH"),
                (23, "rc4-hmac", "HIGH"))


def _kerberos_scan_error():
    return [_ep(_fam_host(66), port=88, protocol="KERBEROS",
                cert_pubkey_alg=None,
                service_detail="kerberos-etypes-unavailable-unrecognised-reply",
                scan_error="unrecognised KRB-ERROR reply",
                scan_error_category="exception")]


# (c) DNSSEC, dnssec_scanner.py:466-474 (one row per DNSKEY), :479-487 NSEC,
# :492-500 DS-MISMATCH, :506-514 SHA1-DS.
def _dnssec_json(dnskeys, ds_records=(), chain_valid=None):
    return json.dumps({"domain": "zone.example", "ns_queried": "192.0.2.53",
                       "signed": True, "dnskeys": list(dnskeys),
                       "ds_records": list(ds_records), "nsec_type": None,
                       "chain_valid": chain_valid})


def _dnskey_rows(n: int, alg_name: str, alg_id: int, roles=("ZSK",)):
    keys = [{"flags": 257 if r == "KSK" else 256, "alg": alg_id,
             "tag": 20000 + i, "key_size": 2048, "role": r}
            for i, r in enumerate(roles)]
    sj = _dnssec_json(keys)
    return [_ep(_fam_host(n), port=53, protocol="DNSSEC",
                cert_pubkey_alg=alg_name, cert_pubkey_size=2048,
                service_detail="dnskey:tag=%d:role=%s" % (k["tag"], k["role"]),
                dnssec_scan_json=sj)
            for k in keys]


def _dnssec_rsasha1():
    return _dnskey_rows(67, "RSASHA1", 5)


def _dnssec_rsasha1_nsec3_sha1():
    return _dnskey_rows(68, "RSASHA1-NSEC3-SHA1", 7)


def _dnssec_rsamd5():
    return _dnskey_rows(69, "RSAMD5", 1)


def _dnssec_dsa():
    return _dnskey_rows(70, "DSA", 3)


def _dnssec_dsa_nsec3_sha1():
    return _dnskey_rows(71, "DSA-NSEC3-SHA1", 6)


def _dnssec_rsasha1_ksk_zsk():
    # One RSASHA1 zone, two DNSKEY rows (KSK + ZSK).
    return _dnskey_rows(72, "RSASHA1", 5, roles=("KSK", "ZSK"))


def _dnssec_rsasha256():
    # Scanner map rates it HIGH; no finding on either surface today.
    return _dnskey_rows(73, "RSASHA256", 8)


def _dnssec_sha1_ds():
    return [_ep(_fam_host(74), port=53, protocol="DNSSEC",
                cert_pubkey_alg="SHA1-DS", cert_pubkey_size=None,
                service_detail="sha1-ds-digest",
                dnssec_scan_json=_dnssec_json(
                    [], [{"key_tag": 20000, "algorithm": 13, "digest_type": 1}]))]


def _dnssec_ds_mismatch():
    return [_ep(_fam_host(75), port=53, protocol="DNSSEC",
                cert_pubkey_alg="DS-MISMATCH", cert_pubkey_size=None,
                service_detail="ds-chain-broken",
                dnssec_scan_json=_dnssec_json([], chain_valid=False))]


def _dnssec_scan_error():
    # dnssec_scanner.py:555-559 records a per-domain failure as an outcome
    # and emits no row; this is the shape a stored, sensor or future errored
    # DNSSEC row takes (scan_error set, no algorithm), for 256-06/256-10.
    return [_ep(_fam_host(76), port=53, protocol="DNSSEC",
                cert_pubkey_alg=None,
                scan_error="TIMEOUT: The DNS operation timed out",
                scan_error_category="timeout")]


# (d) S/MIME, smime_scanner.py:349-361 (one row per certificate attribute,
# severity from _classify_severity :111-131) and :300-308 (error row).
def _smime_row(host, attr, serial, alg, bits, sig, sev, reasons, expired=False,
               fingerprint=None, dn="CN=alice,OU=Users,DC=corp,DC=example"):
    detail = "%s|attr=%s|serial=%s" % (dn, attr, serial)
    if expired:
        detail += "|expired=true"
    body = {"key_alg": alg, "key_bits": bits, "sig_hash": sig,
            "serial": serial, "expired": expired, "reasons": reasons,
            "attr": attr, "user_dn": dn}
    if fingerprint is not None:  # Phase 278 D-58: the scanner now writes it; the older families lack it
        body["fingerprint_sha256"] = fingerprint
    sj = json.dumps(body)
    return _ep(host, port=389, protocol="SMIME", cert_pubkey_alg=alg,
               cert_pubkey_size=bits, cert_sig_alg=sig, service_detail=detail,
               severity=sev, smime_scan_json=sj)


def _smime_rsa_1024():
    return [_smime_row(_fam_host(77), "userCertificate", "5a01", "RSA", 1024,
                       "sha256", "HIGH", ["weak-rsa-key"])]


def _smime_weak_sig():
    return [_smime_row(_fam_host(78), "userCertificate", "5a02", "RSA", 2048,
                       "sha1", "HIGH", ["weak-signing-alg"])]


def _smime_expired_only():
    return [_smime_row(_fam_host(79), "userCertificate", "5a03", "RSA", 2048,
                       "sha256", "MEDIUM", ["expired"], expired=True)]


def _smime_weak_and_expired():
    return [_smime_row(_fam_host(80), "userCertificate", "5a04", "RSA", 1024,
                       "sha256", "HIGH", ["weak-rsa-key", "expired"],
                       expired=True)]


def _smime_two_attrs_same_serial():
    host = _fam_host(81)
    return [_smime_row(host, attr, "5a05", "RSA", 1024, "sha256", "HIGH",
                       ["weak-rsa-key"])
            for attr in ("userCertificate", "userSMIMECertificate")]


def _smime_scan_error():
    return [_ep(_fam_host(82), port=389, protocol="SMIME",
                service_detail="smime-unreachable|base=DC=corp,DC=example",
                scan_error="LDAPSocketOpenError: socket connection error",
                scan_error_category="exception")]


# (e) AD CS, adcs_scanner.py:444-455 (CA rows), :499-516 (template rows,
# severities from _classify_template_escs :199-221), :533-547 (coverage
# gaps) and :460-469 (error row).
def _adcs_ca(n: int, bits: int, sig: str, reason: str):
    reasons = [reason]
    return [_ep(_fam_host(n), port=389, protocol="ADCS",
                cert_pubkey_alg="RSA", cert_pubkey_size=bits, cert_sig_alg=sig,
                service_detail="ca|cn=Corp-Issuing-CA|reason=%s" % reason,
                severity="HIGH",
                adcs_scan_json=json.dumps({"key_alg": "RSA", "key_bits": bits,
                                           "sig_hash": sig, "reasons": reasons,
                                           "ca_cn": "Corp-Issuing-CA"}))]


def _adcs_template(n: int, esc: str, reasons):
    return [_ep(_fam_host(n), port=389, protocol="ADCS",
                service_detail="template|cn=VulnTemplate|%s-%s"
                % (esc.lower(), reasons[0]),
                severity="HIGH",
                adcs_scan_json=json.dumps({"template_cn": "VulnTemplate",
                                           "esc": esc, "reasons": reasons}))]


def _adcs_ca_weak_sig():
    return _adcs_ca(83, 2048, "sha1", "weak-signing-alg")


def _adcs_ca_weak_rsa():
    return _adcs_ca(84, 1024, "sha256", "weak-rsa-key")


def _adcs_esc1():
    return _adcs_template(85, "ESC1", ["enrollee-supplies-subject",
                                       "client-auth-eku", "no-ra-signature"])


def _adcs_esc2():
    return _adcs_template(86, "ESC2", ["any-purpose-eku"])


def _adcs_esc3():
    return _adcs_template(87, "ESC3", ["cert-request-agent-eku",
                                       "no-manager-approval"])


def _adcs_esc6_subca_eku():
    return _adcs_template(88, "ESC6", ["subordinate-ca-eku"])


def _adcs_coverage_gap():
    host = _fam_host(89)
    return [_ep(host, port=389, protocol="ADCS",
                service_detail="coverage-gap|%s|reason=not-ldap-observable" % esc,
                severity="LOW",
                adcs_scan_json=json.dumps({"esc": esc,
                                           "reason": "not-ldap-observable"}))
            for esc in ("ESC4", "ESC5", "ESC7", "ESC8")]


def _adcs_scan_error():
    return [_ep(_fam_host(90), port=389, protocol="ADCS",
                service_detail="adcs-unreachable|base=CN=Configuration,DC=corp,DC=example",
                severity="LOW",
                scan_error="LDAPOperationResult: noSuchObject",
                scan_error_category="exception")]


# (f) TLS leaf key types. tls_scanner._pubkey_info (:118-127) names
# Ed25519/Ed448; DSA and EC arrive only from sensor, stored or other-scanner
# rows (256-RESEARCH.md).
def _ed25519_leaf():
    return [_tls(_fam_host(91), cert_pubkey_alg="Ed25519", cert_pubkey_size=256)]


def _ed448_leaf():
    return [_tls(_fam_host(92), cert_pubkey_alg="Ed448", cert_pubkey_size=456)]


def _dsa_leaf():
    return [_tls(_fam_host(93), cert_pubkey_alg="DSA", cert_pubkey_size=2048)]


def _ec_leaf():
    return [_tls(_fam_host(94), cert_pubkey_alg="EC", cert_pubkey_size=256)]


# (g) Post-handshake failure with an expired leaf: the
# tls_scan_error_with_fields shape plus an expired not_after. Phase 256 D-17:
# both surfaces emit the expired-certificate CRITICAL beside the MEDIUM
# "TLS capability enumeration incomplete".
def _tls_post_handshake_expired():
    return [_tls(_fam_host(95), tls_version="TLSv1",
                 tls_supported_versions=None,
                 cert_subject="CN=legacy-device2", cert_issuer="CN=legacy-device2",
                 cert_not_after=_PAST,
                 scan_error="TLS_ERROR: certificate parse failed after handshake",
                 tls_blocker_reason="TLS_ERROR")]


# (h) run_scan.py:3687-3692 CLOSED inventory row.
def _closed_port_row():
    return [_ep(_fam_host(96), port=8443, protocol="CLOSED",
                service_detail="REFUSED", scan_error="CLOSED: REFUSED")]


# (i) Duplicated broker TLS rows (findings_evaluator.py:1355-1380 judges each
# row): two broker labels at one host:port with the same weak cipher.
def _broker_dup_pair(host: str, port: int):
    return [_ep(host, port=port, protocol=proto, tls_version="TLSv1.2",
                cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA")
            for proto in ("KAFKA-TLS", "AMQPS")]


def _broker_duplicate_rows():
    return _broker_dup_pair(_fam_host(97), 9093)


def _broker_two_endpoints_duplicated():
    host = _fam_host(98)
    return _broker_dup_pair(host, 9093) + _broker_dup_pair(host, 5671)


# (j) 256 review CR-02: one coverage-gap ADVISORY row per category. The report
# emits its INFO coverage_gap finding (excluded from both populations, D-16);
# the dashboard must emit nothing for these rows on the Findings page.
_COVERAGE_ADVISORY_CATEGORIES = (
    ("missing_extra", "pip install 'quirk-scanner[email]'"),
    ("missing_binary", "semgrep is not installed (QRK-INSTALL-002)"),
    ("invalid_input", "vault: 1 entry refused"),
    ("internal_target_refused", "jwks: 1 target refused"),
    ("auth_failed", "vault: authentication failed"),
    ("missing_credentials", "aws: no credentials"),
    ("targets_unreachable", "db: no target answered"),
    ("unexpected_response", "jwks: unexpected document"),
    ("scanner_error", "k8s: scanner error"),
)


def _advisory_coverage(n: int, category: str, error: str):
    def build():
        return [_ep(_fam_host(n), port=0, protocol="ADVISORY",
                    scan_error=error, scan_error_category=category)]
    return build


_ADVISORY_FAMILIES = {
    "advisory_" + cat: _advisory_coverage(100 + i, cat, err)
    for i, (cat, err) in enumerate(_COVERAGE_ADVISORY_CATEGORIES)
}


# Phase 265 D-09: the email-hosts-not-probed notice is NOT a coverage skip.
# Unlike the families above (dashboard silent, 256 D-16), the shared
# scan_error_findings builder emits one INFO coverage_gap notice on BOTH
# surfaces, so it is its own family, not a _COVERAGE_ADVISORY_CATEGORIES entry.
def _email_hosts_not_probed():
    return [_ep(_fam_host(127), port=0, protocol="ADVISORY",
                scan_error=("2 target host(s) were not probed for mail: "
                            "10.0.0.5, 10.0.0.6."),
                scan_error_category="email_hosts_not_probed")]


# Phase 277 D-02: the broker twin of the notice above, same shape, same rule.
def _broker_hosts_not_probed():
    return [_ep(_fam_host(802), port=0, protocol="ADVISORY",
                scan_error=("2 target host(s) were not probed for message "
                            "brokers: 10.0.0.5, 10.0.0.6."),
                scan_error_category="broker_hosts_not_probed")]


# (k) 256 review WR-02: several rows at one host:port that yield the same
# finding. The report collapses them (_dedupe_findings); the dashboard must too.
def _adcs_two_errored_rows():
    """AD CS emits one adcs-unreachable row for CA enumeration and another
    for template enumeration at the same host:port (adcs_scanner.py)."""
    host = _fam_host(110)
    return [_ep(host, port=389, protocol="ADCS",
                service_detail="adcs-unreachable|base=CN=%s" % base,
                severity="LOW", scan_error="LDAPOperationResult: noSuchObject",
                scan_error_category="exception")
            for base in ("Enrollment Services", "Certificate Templates")]


def _tls_two_timeout_rows():
    host = _fam_host(111)
    return [_ep(host, port=443, protocol="TLS", scan_error="TIMEOUT: timed out",
                tls_blocker_reason="TIMEOUT") for _ in range(2)]


def _rsa_2048_two_rows():
    host = _fam_host(112)
    return [_tls(host, cert_pubkey_alg="RSA", cert_pubkey_size=2048)
            for _ in range(2)]


def _ssh_two_rows():
    host = _fam_host(113)
    return [_ep(host, port=22, protocol="SSH") for _ in range(2)]


# (l) 256 review WR-05: HTTP findings the rewrite retitles.
def _http_on_tls_port_with_blocked_pair():
    host = _fam_host(114)
    return [_ep(host, port=443, protocol="HTTP"),
            _ep(host, port=443, protocol="TLS",
                scan_error="TLS_HANDSHAKE_FAILED: handshake failure",
                tls_blocker_reason="TLS_HANDSHAKE_FAILED")]


def _http_on_tls_port_with_blocker_only_sibling():
    """A stored TLS row with the TIMEOUT blocker but no scan_error: no
    sibling finding exists, so the rewritten HTTP finding is the only one."""
    host = _fam_host(115)
    return [_ep(host, port=443, protocol="HTTP"),
            _ep(host, port=443, protocol="TLS", tls_blocker_reason="TIMEOUT")]


# (m) 256 review WR-06: an ECDSA key of unknown size (stored 0), the ECDSA
# counterpart of rsa_size_0.
def _ecdsa_size_0():
    return [_tls(_fam_host(116), cert_pubkey_alg="ECDSA", cert_pubkey_size=0)]


# (n) 256 review WR-04: two broker rows at one endpoint carrying different
# cipher evidence (sslyze's first accepted suite on the Kafka row, the
# negotiated suite on the Redis row). Both are kept; one weak row is enough
# for the one weak-cipher finding, whatever the order.
def _broker_duplicate_distinct_ciphers():
    host = _fam_host(117)
    return [_ep(host, port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"),
            _ep(host, port=9093, protocol="REDIS-TLS", tls_version="TLSv1.2",
                cipher_suite="TLS_RSA_WITH_AES_128_CBC_SHA")]


# (p) 256 review iteration 2 WR-01: same-address duplicates whose dashboard
# text carries a per-row value (key size, TLS version) while the report's
# recommendation for the title is constant. The report keeps one finding; the
# dashboard must too (it dedupes on the report's own key). The last two keep
# two findings on both surfaces (the report's recommendation differs).
def _rsa_undersized_two_sizes_one_address():
    host = _fam_host(119)
    return [_tls(host, cert_pubkey_alg="RSA", cert_pubkey_size=size)
            for size in (1024, 512)]


def _ecdsa_undersized_two_sizes_one_address():
    host = _fam_host(120)
    return [_tls(host, cert_pubkey_alg="ECDSA", cert_pubkey_size=size)
            for size in (192, 224)]


def _legacy_tls_two_versions_one_address():
    host = _fam_host(121)
    return [_tls(host, tls_version=v, tls_supported_versions=v)
            for v in ("TLSv1", "TLSv1.1")]


def _weak_sig_hash_ca_and_self_signed_one_address():
    host = _fam_host(122)
    return [_tls(host, cert_sig_alg="sha1"),
            _tls(host, cert_sig_alg="sha1", cert_subject="CN=self",
                 cert_issuer="CN=self")]


def _expired_two_dates_one_address():
    host = _fam_host(123)
    return [_tls(host, cert_not_after=d)
            for d in (_PAST, datetime.datetime(2021, 6, 1))]


# (q) 256 review iteration 2 IN-01: a TLS row blocked by its scan error with
# no tls_blocker_reason (TIMEOUT, TLS_HANDSHAKE_FAILED) beside an HTTP row.
# The row's own finding is "TLS handshake blocked assessment", so its HTTP
# sibling must read blocked too, not HIGH "HTTP on TLS-designated port".
def _http_on_tls_port_with_scan_error_blocked_sibling():
    host = _fam_host(124)
    return [_ep(host, port=443, protocol="HTTP"),
            _ep(host, port=443, protocol="TLS", scan_error="TIMEOUT: timed out")]


# (r) 256 review iteration 2 IN-03: three rows at one address (HTTP, a blocked
# TLS row and an mTLS TLS row), so the row-order gate's permutation leg sees a
# cross-row rule over more than two rows (forward and reversed share the
# middle row).
def _http_on_tls_port_with_blocked_and_mtls_siblings():
    host = _fam_host(125)
    return [_ep(host, port=443, protocol="HTTP"),
            _ep(host, port=443, protocol="TLS",
                scan_error="TLS_HANDSHAKE_FAILED: handshake failure",
                tls_blocker_reason="TLS_HANDSHAKE_FAILED"),
            _ep(host, port=443, protocol="TLS", tls_version="TLSv1.3",
                tls_blocker_reason="MTLS_REQUIRED")]


# (o) 256 review WR-03: the D-18 shape of an mTLS rejection during capability
# enumeration (scan_error MTLS_REQUIRED, version recorded, no blocker) beside
# an HTTP row. The rewrite must read mtls_required_variant, not the raw blocker.
def _http_on_tls_port_with_mtls_no_blocker():
    host = _fam_host(118)
    return [_ep(host, port=443, protocol="HTTP"),
            _ep(host, port=443, protocol="TLS", tls_version="TLSv1.3",
                scan_error="MTLS_REQUIRED: tlsv13 alert certificate required")]


# (u) Phase 271 D-09(2): REST fuzz families. Every title the fuzz builder
# emits is covered, on both derivers, alone and beside a TLS twin at the same
# host:port. The marker is a fixture-local literal on purpose: the 258 census
# (plan 271-04) imports this fixture beside a pre-271 ``quirk`` tree that has no
# fuzz-catalogue leaf module; tests/test_rest_fuzz_findings_271.py pins the literal
# to the catalogue's prefix so the two cannot drift.
_REST_FUZZ_MARKER = "rest_fuzz_observed:"


def _fuzz(host: str, kind: str, severity: str, notes=None, **kw):
    return _ep(host, port=443, protocol="REST_FUZZ", service_detail=kind,
               severity=severity, tls_enum_notes=notes, **kw)


# A-11 (271 review CR-01): alg_confusion is marker-gated like the three
# connection probes. The marker records that a tampered-signature control token
# was refused while the forged token was accepted.
def _rest_fuzz_alg_confusion():
    return [_fuzz(_fam_host(128), "alg_confusion", "CRITICAL",
                  _REST_FUZZ_MARKER + "control=401;forged=200")]


# A-11: an alg_confusion row stored before the control request existed (no
# marker) yields nothing on either deriver.
def _rest_fuzz_alg_confusion_unmarked():
    return [_fuzz(_fam_host(139), "alg_confusion", "CRITICAL")]


def _rest_fuzz_cipher_weak_observed():
    return [_fuzz(_fam_host(129), "cipher_weak", "HIGH",
                  _REST_FUZZ_MARKER + "negotiated=ECDHE-RSA-NULL-SHA")]


def _rest_fuzz_tls_downgrade_observed():
    return [_fuzz(_fam_host(130), "tls_downgrade_accepted", "LOW",
                  _REST_FUZZ_MARKER + "accepted=TLSv1")]


def _rest_fuzz_hsts_missing_observed():
    return [_fuzz(_fam_host(131), "hsts_missing", "MEDIUM",
                  _REST_FUZZ_MARKER + "https")]


def _rest_fuzz_http_creds():
    return [_fuzz(_fam_host(132), "http_creds", "MEDIUM")]


def _rest_fuzz_info_rows():
    host = _fam_host(133)
    return [_fuzz(host, "probe_skipped", "INFO"),
            _fuzz(host, "schemathesis not installed", "INFO",
                  scan_error_category="missing_extra")]


def _rest_fuzz_stored_unmarked():
    host = _fam_host(134)
    return [_fuzz(host, "cipher_weak", "HIGH"),
            _fuzz(host, "tls_downgrade_accepted", "HIGH"),
            _fuzz(host, "hsts_missing", "HIGH")]


def _rest_fuzz_cipher_weak_with_tls_twin():
    host = _fam_host(135)
    return [_tls(host, tls_weak_ciphers_present=True),
            _fuzz(host, "cipher_weak", "HIGH",
                  _REST_FUZZ_MARKER + "negotiated=ECDHE-RSA-NULL-SHA")]


def _rest_fuzz_downgrade_with_tls_twin():
    host = _fam_host(136)
    return [_tls(host, tls_version="TLSv1.2",
                 tls_supported_versions="TLSv1.2,TLSv1.1"),
            _fuzz(host, "tls_downgrade_accepted", "LOW",
                  _REST_FUZZ_MARKER + "accepted=TLSv1")]


# A scan error on a REST_FUZZ row is terminal on both surfaces (the row is not
# a post-handshake TLS failure), so the fuzz finding is suppressed beside the
# scan-error INFO. Pins the order both derivers apply.
def _rest_fuzz_with_scan_error():
    return [_fuzz(_fam_host(137), "alg_confusion", "CRITICAL",
                  _REST_FUZZ_MARKER + "control=401;forged=200",
                  scan_error="TIMEOUT: timed out"),
            _fuzz(_fam_host(138), "http_creds", "MEDIUM",
                  scan_error="TIMEOUT: timed out")]


# (v) Phase 276 (ADCS-12, DNSSEC-10): AD CS and DNSSEC checks that did not
# complete. The structured key (adcs_scan_json["not_assessed"],
# dnssec_scan_json["not_checked"]) is the row contract plans 06 and 07 emit.
def _adcs_na_row(host, na, scan_error, sd, **extra):
    body = {"not_assessed": na}
    body.update(extra)
    return _ep(host, port=389, protocol="ADCS", service_detail=sd,
               severity="LOW", scan_error=scan_error,
               scan_error_category="exception",
               adcs_scan_json=json.dumps(body))


def _adcs_ca_not_assessed():
    return [_adcs_na_row(
        _fam_host(140), "ca-certificate",
        "CA certificate for Corp-Issuing-CA could not be read",
        "ca|cn=Corp-Issuing-CA|not-assessed",
        ca_cn="Corp-Issuing-CA", cause="unreadable")]


def _adcs_two_cas_not_assessed():
    return [_adcs_na_row(
        _fam_host(141), "ca-certificate",
        "CA certificate for %s could not be read" % cn,
        "ca|cn=%s|not-assessed" % cn, ca_cn=cn, cause="absent")
        for cn in ("Corp-Issuing-CA", "Corp-Root-CA")]


def _adcs_schema_gap():
    return [_adcs_na_row(
        _fam_host(142), "template-attributes",
        "Template attributes missing from the schema: msPKI-RA-Signature",
        "adcs-schema-gap|template",
        missing_attributes=["msPKI-RA-Signature"],
        lost_checks=["ESC3"], partial_checks=["ESC2"])]


def _adcs_ca_named_esc1_not_assessed():
    # A hostile CA name must not tick the weak-template counter (D-30).
    return [_adcs_na_row(
        _fam_host(143), "ca-certificate",
        "CA certificate for ESC1-CA could not be read",
        "ca|cn=ESC1-CA|not-assessed", ca_cn="ESC1-CA", cause="unreadable")]


def _adcs_container_not_found():
    return [_adcs_na_row(
        _fam_host(144), "all",
        "LDAPOperationResult: noSuchObject",
        "adcs-unreachable|base=CN=Configuration,DC=corp,DC=example",
        cause="container-not-found",
        bases=["CN=Enrollment Services,CN=Public Key Services,CN=Services,"
               "CN=Configuration,DC=corp,DC=example",
               "CN=Certificate Templates,CN=Public Key Services,CN=Services,"
               "CN=Configuration,DC=corp,DC=example"])]


def _adcs_template_container_not_found():
    base = ("CN=Certificate Templates,CN=Public Key Services,CN=Services,"
            "CN=Configuration,DC=corp,DC=example")
    return [_adcs_na_row(
        _fam_host(145), "template-enumeration",
        "LDAPOperationResult: noSuchObject",
        "adcs-unreachable|base=" + base,
        cause="container-not-found", bases=[base])]


def _dnssec_not_checked():
    err = _ep(_fam_host(146), port=53, protocol="DNSSEC",
              cert_pubkey_alg=None, severity="LOW",
              service_detail="dnssec-checks-not-completed",
              scan_error="TIMEOUT: The DNS operation timed out",
              scan_error_category="timeout",
              dnssec_scan_json=json.dumps({
                  "domain": "zone.example", "not_checked": [
                      {"check": "DS", "reason": "parent zone did not answer"},
                      {"check": "NSEC", "reason": "NSEC query timed out"}]}))
    return [err] + _dnskey_rows(146, "ECDSAP256SHA256", 13)


# (w) Phase 278 SPEC-04: OpenAPI document rows (the spec's own statements).
_OA_OPS3 = ('openapi_operations:{"total":3,"operations":["GET /pets","POST /pets",'
            '"DELETE /pets/{id}"],"omitted":0}')


def _oa(host, port, detail, severity, notes=None, **kw):
    return _ep(host, port=port, protocol="OPENAPI", service_detail=detail,
               severity=severity, tls_enum_notes=notes, **kw)


def _openapi_plaintext_server():
    return [_oa(_fam_host(148), 8080, "plaintext_server", "HIGH")]


def _openapi_unauth_operations():
    return [_oa(_fam_host(149), 443, "unauthenticated_operations", "MEDIUM", _OA_OPS3)]


def _openapi_both():
    host = _fam_host(150)
    return [_oa(host, 80, "plaintext_server", "HIGH"),
            _oa(host, 80, "unauthenticated_operations", "MEDIUM", _OA_OPS3)]


def _openapi_loopback_server():
    return [_oa("127.0.0.1", 3000, "plaintext_server", "INFO")]


def _openapi_old_rows():
    """Rows of an older version: ``host:port`` in the host column (Phase 278 D-03)."""
    host = "%s:8080" % _fam_host(151)
    return [_oa(host, 80, "plaintext_server", "HIGH"),
            _oa(host, 443, "unauthenticated_endpoint:GET /pets", "MEDIUM"),
            _oa(host, 443, "unauthenticated_endpoint:POST /pets", "MEDIUM")]


def _openapi_scan_error():
    return [_oa(_fam_host(152), 80, "plaintext_server", "HIGH",
                scan_error="TIMEOUT: timed out")]


# D-25: the fuzzer's http_creds row and the spec's plaintext row of one scan are one finding.
def _openapi_with_fuzz_http_creds():
    run = "2026-12-28T10:00:00"
    return [_oa(_fam_host(153), 80, "plaintext_server", "HIGH", scan_run_id=run),
            _fuzz(_fam_host(154), "http_creds", "MEDIUM", scan_run_id=run)]


# (x) Phase 278 plan 05 (D-18, D-35, D-40): weak suites a broker accepts, with the weak verdict and
# its names stored beside a stored suite that is better (or none), and stored weak suites the
# finding used to miss (NULL, anonymous, ECDHE with 3DES).
def _broker_weak_suite_not_stored():
    return [_ep(_fam_host(160), port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.3",
                cipher_suite="TLS_AES_256_GCM_SHA384", tls_suite_check="weak",
                tls_weak_suites="TLS_RSA_WITH_AES_128_CBC_SHA")]


def _broker_weak_null():
    return [_ep(_fam_host(161), port=9093, protocol="KAFKA-TLS", tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_NULL_SHA")]


def _broker_weak_anon():
    return [_ep(_fam_host(162), port=5671, protocol="AMQPS", tls_version="TLSv1.2",
                cipher_suite="TLS_DH_anon_WITH_AES_128_CBC_SHA")]


def _broker_weak_ecdhe_3des():
    return [_ep(_fam_host(163), port=6380, protocol="REDIS-TLS", tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA")]


def _broker_weak_no_version():
    # A TLS 1.0 only server: the verdict and names are stored, no version and no suite.
    return [_ep(_fam_host(164), port=9093, protocol="KAFKA-TLS", tls_suite_check="weak",
                tls_weak_suites="TLS_RSA_WITH_AES_128_CBC_SHA,TLS_RSA_WITH_NULL_SHA")]


# (y) Phase 278 plan 06 (D-19, D-35, D-40): the same for email TLS rows. The stored suite is the first of
# the highest version; the weak verdict and its names travel beside it.
def _email_weak_suite_not_stored():
    return [_ep(_fam_host(170), port=25, protocol="SMTP-STARTTLS", tls_version="TLSv1.3",
                cipher_suite="TLS_AES_256_GCM_SHA384", tls_pfs_supported=True, tls_suite_check="weak",
                tls_weak_suites="TLS_RSA_WITH_AES_128_CBC_SHA")]


def _email_implicit_weak_suite_not_stored():
    return [_ep(_fam_host(171), port=465, protocol="SMTPS", tls_version="TLSv1.3",
                cipher_suite="TLS_AES_256_GCM_SHA384", tls_pfs_supported=True, tls_suite_check="weak",
                tls_weak_suites="TLS_RSA_WITH_AES_128_CBC_SHA")]


def _email_weak_null():
    # Before 278 a NULL suite fell into the MEDIUM "advertises ECDHE"; now it is the HIGH.
    return [_ep(_fam_host(172), port=587, protocol="SMTP-STARTTLS", tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_NULL_SHA", tls_pfs_supported=False)]


def _email_weak_ecdhe_3des():
    return [_ep(_fam_host(173), port=993, protocol="IMAPS", tls_version="TLSv1.2",
                cipher_suite="TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", tls_pfs_supported=True)]


# (z) Phase 278 plan 08 D-12, D-13, D-33, D-36: identity counters equal their findings.
def _smime_same_cert_two_attributes():
    """One certificate (RSA-1024 and expired) published in both attributes: ONE finding, one weak key."""
    host = _fam_host(174)
    return [_smime_row(host, attr, "5a06", "RSA", 1024, "sha256", "HIGH",
                       ["weak-rsa-key", "expired"], expired=True)
            for attr in ("userCertificate", "userSMIMECertificate")]


def _smime_two_issuers_same_serial():
    """Two users' certificates from two issuers (self-signed, serial 1 each): TWO findings (D-58)."""
    host = _fam_host(178)
    return [_smime_row(host, "userCertificate", "1", "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"],
                       fingerprint=fp, dn="uid=%s,ou=people,dc=corp" % who)
            for who, fp in (("alice", "a" * 64), ("bob", "b" * 64))]


def _smime_same_certificate_two_users():
    """One certificate published for two users: ONE finding (D-58), whatever the DN."""
    host = _fam_host(179)
    return [_smime_row(host, "userCertificate", "1", "RSA", 1024, "sha256", "HIGH", ["weak-rsa-key"],
                       fingerprint="c" * 64, dn="uid=%s,ou=people,dc=corp" % who)
            for who in ("alice", "bob")]


def _smime_hostile_dn_tokens():
    """A row written before D-58 whose DN carries separator tokens: the serial and expiry are the scanner's."""
    return [_smime_row(_fam_host(180), "userCertificate", "5a0a", "RSA", 1024, "sha256", "HIGH",
                       ["weak-rsa-key"], dn="uid=x|serial=beef|attr=y|expired=true,ou=people")]


def _smime_ec256_healthy():
    """An EC-256 certificate: not a weak key, no finding."""
    return [_smime_row(_fam_host(175), "userCertificate", "5a07", "EC", 256, "sha256", "INFO", [])]


def _adcs_ca_name_looks_weak():
    """A CA whose NAME reads like a hash reason; its real reason is the undersized key."""
    return [_ep(_fam_host(176), port=389, protocol="ADCS", cert_pubkey_alg="RSA",
                cert_pubkey_size=1024, cert_sig_alg="sha256",
                service_detail="ca|cn=weak-signing-alg|reason=weak-rsa-key", severity="HIGH",
                adcs_scan_json=json.dumps({"key_alg": "RSA", "key_bits": 1024, "sig_hash": "sha256",
                                           "reasons": ["weak-rsa-key"], "ca_cn": "weak-signing-alg"}))]


def _adcs_template_name_looks_esc2():
    """A template whose NAME reads like ESC2; its real finding is the ESC6 partial signal."""
    return [_ep(_fam_host(177), port=389, protocol="ADCS",
                service_detail="template|cn=esc2-web|esc6-subca-eku", severity="MEDIUM",
                adcs_scan_json=json.dumps({"template_cn": "esc2-web", "esc": "ESC6",
                                           "reasons": ["subca-eku"]}))]


FAMILY_ROWS: Dict[str, Callable[[], List[CryptoEndpoint]]] = {
    "legacy_max_tls10": _legacy_max_tls10,
    "legacy_max_sslv3": _legacy_max_sslv3,
    "legacy_offered_with_tls12": _legacy_offered_with_tls12,
    "weak_cipher": _weak_cipher,
    "ecdsa_192": _ecdsa_192,
    "rsa_1024": _rsa_1024,
    "cert_expired": _cert_expired,
    "cert_near_expiry": _cert_near_expiry,
    "tls_untrusted_ca": _tls_untrusted_ca,
    "tls_self_signed": _tls_self_signed,
    "container_openssl_111": _container_openssl_111,
    "container_openssl_102": _container_openssl_102,
    "container_pycrypto_old": _container_pycrypto_old,
    "container_scan_error": _container_scan_error,
    "kerberos_rc4": _kerberos_rc4,
    "dnssec_none": _dnssec_none,
    "dnssec_nsec": _dnssec_nsec,
    "email_weak": _email_weak,
    "broker": _broker,
    "broker_tls_weak": _broker_tls_weak,
    "plaintext_amqp": _plaintext_amqp,
    "plaintext_redis": _plaintext_redis,
    "plaintext_redis_noauth": _plaintext_redis_noauth,
    "plaintext_redis_unknown": _plaintext_redis_unknown,
    "codesign": _codesign,
    "codesign_weak_alg": _codesign_weak_alg,
    "saml": _saml,
    "saml_weak_encryption": _saml_weak_encryption,
    "saml_sha1": _saml_sha1,
    "saml_oidc_rs256": _saml_oidc_rs256,
    "plaintext_http": _plaintext_http,
    "http_on_tls_port": _http_on_tls_port,
    "http_on_tls_port_with_mtls_pair": _http_on_tls_port_with_mtls_pair,
    "http_on_tls_port_with_mtls_pair_tls_first": (
        _http_on_tls_port_with_mtls_pair_tls_first),
    "http_on_tls_port_with_mtls_handshake_pair": (
        _http_on_tls_port_with_mtls_handshake_pair),
    "jwks_verify_disabled": _jwks_verify_disabled,
    "bearer_unsigned": _bearer_unsigned,
    "tls_scan_error_with_fields": _tls_scan_error_with_fields,
    "http_scan_error": _http_scan_error,
    "legacy_inconsistent_max": _legacy_inconsistent_max,
    "legacy_supported_only": _legacy_supported_only,
    "ecdsa_256": _ecdsa_256,
    "rsa_2048": _rsa_2048,
    "cert_sha1_leaf": _cert_sha1_leaf,
    "cert_sha1_self_signed": _cert_sha1_self_signed,
    "rsa_size_0": _rsa_size_0,
    "rsa_pss_1024": _rsa_pss_1024,
    "rsa_pss_2048": _rsa_pss_2048,
    "jwks_alg_none": _jwks_alg_none,
    "jwks_secret_material": _jwks_secret_material,
    "jwks_hmac_no_material": _jwks_hmac_no_material,
    "jwks_rsa_1024": _jwks_rsa_1024,
    # Phase 256-01 (a): previously uncovered title sites.
    "codesign_expiring_90d": _codesign_expiring_90d,
    "container_crypto_lib": _container_crypto_lib,
    "container_qv_crypto_lib": _container_qv_crypto_lib,
    "container_python_cryptography_old": _container_python_cryptography_old,
    "container_libgcrypt_old": _container_libgcrypt_old,
    "container_pyopenssl_old": _container_pyopenssl_old,
    "tls_legacy_suites": _tls_legacy_suites,
    "email_non_pfs": _email_non_pfs,
    "smtp_starttls_downgrade": _smtp_starttls_downgrade,
    "ssh_classical_kex": _ssh_classical_kex,
    "source_scan_error": _source_scan_error,
    "tls_handshake_failed": _tls_handshake_failed,
    "unknown_open_service": _unknown_open_service,
    # (b) Kerberos.
    "kerberos_des_crc": _kerberos_des_crc,
    "kerberos_des_md5": _kerberos_des_md5,
    "kerberos_aes128": _kerberos_aes128,
    "kerberos_aes256_only": _kerberos_aes256_only,
    "kerberos_mixed": _kerberos_mixed,
    "kerberos_scan_error": _kerberos_scan_error,
    # (c) DNSSEC.
    "dnssec_rsasha1": _dnssec_rsasha1,
    "dnssec_rsasha1_nsec3_sha1": _dnssec_rsasha1_nsec3_sha1,
    "dnssec_rsamd5": _dnssec_rsamd5,
    "dnssec_dsa": _dnssec_dsa,
    "dnssec_dsa_nsec3_sha1": _dnssec_dsa_nsec3_sha1,
    "dnssec_sha1_ds": _dnssec_sha1_ds,
    "dnssec_ds_mismatch": _dnssec_ds_mismatch,
    "dnssec_rsasha1_ksk_zsk": _dnssec_rsasha1_ksk_zsk,
    "dnssec_rsasha256": _dnssec_rsasha256,
    "dnssec_scan_error": _dnssec_scan_error,
    # (d) S/MIME.
    "smime_rsa_1024": _smime_rsa_1024,
    "smime_weak_sig": _smime_weak_sig,
    "smime_expired_only": _smime_expired_only,
    "smime_weak_and_expired": _smime_weak_and_expired,
    "smime_two_attrs_same_serial": _smime_two_attrs_same_serial,
    "smime_scan_error": _smime_scan_error,
    # (e) AD CS.
    "adcs_ca_weak_sig": _adcs_ca_weak_sig,
    "adcs_ca_weak_rsa": _adcs_ca_weak_rsa,
    "adcs_esc1": _adcs_esc1,
    "adcs_esc2": _adcs_esc2,
    "adcs_esc3": _adcs_esc3,
    "adcs_esc6_subca_eku": _adcs_esc6_subca_eku,
    "adcs_coverage_gap": _adcs_coverage_gap,
    "adcs_scan_error": _adcs_scan_error,
    # (f) TLS leaf key types.
    "ed25519_leaf": _ed25519_leaf,
    "ed448_leaf": _ed448_leaf,
    "dsa_leaf": _dsa_leaf,
    "ec_leaf": _ec_leaf,
    # (g)-(i)
    "tls_post_handshake_expired": _tls_post_handshake_expired,
    "closed_port_row": _closed_port_row,
    "broker_duplicate_rows": _broker_duplicate_rows,
    "broker_two_endpoints_duplicated": _broker_two_endpoints_duplicated,
    # (j)
    **_ADVISORY_FAMILIES,
    # (k)
    "adcs_two_errored_rows": _adcs_two_errored_rows,
    "tls_two_timeout_rows": _tls_two_timeout_rows,
    "rsa_2048_two_rows": _rsa_2048_two_rows,
    "ssh_two_rows": _ssh_two_rows,
    # (l)
    "http_on_tls_port_with_blocked_pair": _http_on_tls_port_with_blocked_pair,
    "http_on_tls_port_with_blocker_only_sibling": (
        _http_on_tls_port_with_blocker_only_sibling),
    # (m)
    "ecdsa_size_0": _ecdsa_size_0,
    # (n)
    "broker_duplicate_distinct_ciphers": _broker_duplicate_distinct_ciphers,
    # (o)
    "http_on_tls_port_with_mtls_no_blocker": _http_on_tls_port_with_mtls_no_blocker,
    # (p)
    "rsa_undersized_two_sizes_one_address": _rsa_undersized_two_sizes_one_address,
    "ecdsa_undersized_two_sizes_one_address": _ecdsa_undersized_two_sizes_one_address,
    "legacy_tls_two_versions_one_address": _legacy_tls_two_versions_one_address,
    "weak_sig_hash_ca_and_self_signed_one_address": (
        _weak_sig_hash_ca_and_self_signed_one_address),
    "expired_two_dates_one_address": _expired_two_dates_one_address,
    # (q)
    "http_on_tls_port_with_scan_error_blocked_sibling": (
        _http_on_tls_port_with_scan_error_blocked_sibling),
    # (r)
    "http_on_tls_port_with_blocked_and_mtls_siblings": (
        _http_on_tls_port_with_blocked_and_mtls_siblings),
    # (s) Phase 265 D-02: mail server without STARTTLS, HIGH on both surfaces.
    "starttls_not_offered": _starttls_not_offered,
    # (t) Phase 265 D-09: INFO coverage_gap notice on both surfaces.
    "email_hosts_not_probed": _email_hosts_not_probed,
    # (t2) Phase 277 D-02: the broker twin, INFO coverage_gap on both surfaces.
    "broker_hosts_not_probed": _broker_hosts_not_probed,
    # (u) Phase 271 D-09(2): REST fuzz families.
    "rest_fuzz_alg_confusion": _rest_fuzz_alg_confusion,
    "rest_fuzz_alg_confusion_unmarked": _rest_fuzz_alg_confusion_unmarked,
    "rest_fuzz_cipher_weak_observed": _rest_fuzz_cipher_weak_observed,
    "rest_fuzz_tls_downgrade_observed": _rest_fuzz_tls_downgrade_observed,
    "rest_fuzz_hsts_missing_observed": _rest_fuzz_hsts_missing_observed,
    "rest_fuzz_http_creds": _rest_fuzz_http_creds,
    "rest_fuzz_info_rows": _rest_fuzz_info_rows,
    "rest_fuzz_stored_unmarked": _rest_fuzz_stored_unmarked,
    "rest_fuzz_cipher_weak_with_tls_twin": _rest_fuzz_cipher_weak_with_tls_twin,
    "rest_fuzz_downgrade_with_tls_twin": _rest_fuzz_downgrade_with_tls_twin,
    "rest_fuzz_with_scan_error": _rest_fuzz_with_scan_error,
    # (v) Phase 276 ADCS-12 / DNSSEC-10: checks that did not complete.
    "adcs_ca_not_assessed": _adcs_ca_not_assessed,
    "adcs_two_cas_not_assessed": _adcs_two_cas_not_assessed,
    "adcs_schema_gap": _adcs_schema_gap,
    "adcs_ca_named_esc1_not_assessed": _adcs_ca_named_esc1_not_assessed,
    "adcs_container_not_found": _adcs_container_not_found,
    "adcs_template_container_not_found": _adcs_template_container_not_found,
    "dnssec_not_checked": _dnssec_not_checked,
    # (w) Phase 278 SPEC-04: the two OpenAPI findings.
    "openapi_plaintext_server": _openapi_plaintext_server,
    "openapi_unauth_operations": _openapi_unauth_operations,
    "openapi_both": _openapi_both,
    "openapi_loopback_server": _openapi_loopback_server,
    "openapi_old_rows": _openapi_old_rows,
    "openapi_scan_error": _openapi_scan_error,
    "openapi_with_fuzz_http_creds": _openapi_with_fuzz_http_creds,
    # (x) Phase 278 plan 05 D-18/D-35/D-40: weak broker suites, stored or only named.
    "broker_weak_suite_not_stored": _broker_weak_suite_not_stored,
    "broker_weak_null": _broker_weak_null,
    "broker_weak_anon": _broker_weak_anon,
    "broker_weak_ecdhe_3des": _broker_weak_ecdhe_3des,
    "broker_weak_no_version": _broker_weak_no_version,
    # (y) Phase 278 plan 06 D-19/D-35/D-40: weak email suites, stored or only named.
    "email_weak_suite_not_stored": _email_weak_suite_not_stored,
    "email_implicit_weak_suite_not_stored": _email_implicit_weak_suite_not_stored,
    "email_weak_null": _email_weak_null,
    "email_weak_ecdhe_3des": _email_weak_ecdhe_3des,
    # (z) Phase 278 plan 08: identity counters equal their findings.
    "smime_same_cert_two_attributes": _smime_same_cert_two_attributes,
    "smime_ec256_healthy": _smime_ec256_healthy,
    "smime_two_issuers_same_serial": _smime_two_issuers_same_serial,
    "smime_same_certificate_two_users": _smime_same_certificate_two_users,
    "smime_hostile_dn_tokens": _smime_hostile_dn_tokens,
    "adcs_ca_name_looks_weak": _adcs_ca_name_looks_weak,
    "adcs_template_name_looks_esc2": _adcs_template_name_looks_esc2,
}


def ALL_ROWS() -> List[CryptoEndpoint]:
    rows: List[CryptoEndpoint] = []
    for build in FAMILY_ROWS.values():
        rows.extend(build())
    return rows
