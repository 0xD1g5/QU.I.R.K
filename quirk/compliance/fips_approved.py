"""Phase 263-01 (CBOM-06, D-02..D-06): FIPS 140-3 approved-algorithm table.

The TENTH staleness-gated catalog in CLAUDE.md's "Staleness Review Cadence"
(after QRAMM, compliance mappings, CMVP, firmware CVE, SNMP vendor matrix,
BACnet vendors, hardware EOL, hardware PQC readiness and the EO 14412 deadline
catalog). 365-day cadence: NIST's approved-function lists and the FIPS 140-3
Implementation Guidance change a few times a year, and rows here carry a
per-row ``basis`` naming the publication and section.

Purpose: ``quirk:fips140-3-status`` must come from an explicit approved-algorithm
table, not from the post-quantum level. ``fips_status()`` returns exactly one of
``approved`` / ``non-approved`` / ``unknown``. ``unknown`` is returned only for
names the table does not disposition (for example the classifier fallback
``PSK``); it is never a FIPS judgement. The value ``certified`` is never emitted
here (v4.10-D-01); module certification is the CMVP catalog's concern.

Names are normalised through ``quirk.cbom.classifier.resolve_algorithm_key``,
the same helper ``classify_algorithm`` uses, so the two cannot disagree.

Sources (all re-read when ``last_verified`` was set; the per-key worksheet and
read log live in the Phase 263 evidence directory): SP 800-140C and SP 800-140D
(CMVP approved functions / SSP establishment), the FIPS 140-3 Implementation
Guidance (C.A, C.D, C.F, C.K, C.M, D.S), SP 800-131A Rev. 2, FIPS 186-5,
SP 800-186, SP 800-56A Rev. 3 Appendix D, FIPS 203/204/205 and SP 800-227.

RE-VERIFICATION RULE: never bump ``last_verified`` without re-reading every
row's ``basis`` against its source. The date is an attestation; bumping it to
clear a red gate fabricates that attestation. A deferral recorded in STATE.md
is honest, a bumped date is not.

Row format: ``{"status": "approved" | "non-approved", "basis": str,
"min_key_size": int (optional)}``. ``min_key_size`` is applied only on rows that
declare it, against the key size given to ``fips_status`` or parsed from a
``<family>-<size>`` name.

Zero network calls, stdlib only.
"""
from __future__ import annotations

import datetime

from quirk.cbom.classifier import _SIZED_FAMILY_RE, resolve_algorithm_key
from quirk.util.staleness import resolve_today

STALENESS_THRESHOLD_DAYS: int = 365

FIPS_APPROVED_TABLE_META: dict = {
    "version": "1.0",
    "source": (
        "NIST SP 800-140C / SP 800-140D (CMVP approved functions), "
        "FIPS 140-3 Implementation Guidance, SP 800-131A Rev. 2, "
        "FIPS 186-5, SP 800-186, SP 800-56A Rev. 3, FIPS 203/204/205, SP 800-227"
    ),
    "source_url": (
        "https://csrc.nist.gov/projects/cryptographic-module-validation-program/"
        "sp-800-140-series-supplemental-information/sp800-140c"
    ),
    "last_verified": "2026-12-21",
}

STATUS_APPROVED = "approved"
STATUS_NON_APPROVED = "non-approved"
STATUS_UNKNOWN = "unknown"

FIPS_APPROVED: dict[str, dict] = {
    "3des": {
        "status": "non-approved",
        "basis": (
            "SP 800-140C 6.2.2.2 note: as of 2024-01-01 three-key TDEA is approved "
            "only for decryption/unwrapping/CMAC verification (legacy); a cipher is "
            "non-approved"
        ),
    },
    "aes": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-128": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-128-cbc": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-128-ccm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-128-ccm-8": {
        "status": "approved",
        "basis": (
            "AES-CCM (SP 800-38C, SP 800-140C 6.2.2.1); SP 800-38C permits a 32-bit "
            "tag, so the 8-octet-tag CCM_8 variant stays within the mode"
        ),
    },
    "aes-128-gcm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-192": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-256": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-256-cbc": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-256-ccm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes-256-ccm-8": {
        "status": "approved",
        "basis": (
            "AES-CCM (SP 800-38C, SP 800-140C 6.2.2.1); SP 800-38C permits a 32-bit "
            "tag, so the 8-octet-tag CCM_8 variant stays within the mode"
        ),
    },
    "aes-256-gcm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes128-ctr": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes128-cts-hmac-sha1-96": {
        "status": "non-approved",
        "basis": (
            "AES-CTS and HMAC-SHA-1-96 are approved primitives (SP 800-140C 6.2.2.1; "
            "IG C.D) but the RFC 3961/3962 Kerberos key derivation is not among the "
            "KDFs listed in SP 800-140D 6.2.3 / 6.2.8; conservative non-approved"
        ),
    },
    "aes128-gcm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes192-ctr": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes256-ctr": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "aes256-cts-hmac-sha1-96": {
        "status": "non-approved",
        "basis": (
            "AES-CTS and HMAC-SHA-1-96 are approved primitives (SP 800-140C 6.2.2.1; "
            "IG C.D) but the RFC 3961/3962 Kerberos key derivation is not among the "
            "KDFs listed in SP 800-140D 6.2.3 / 6.2.8; conservative non-approved"
        ),
    },
    "aes256-cts-hmac-sha384-192": {
        "status": "approved",
        "basis": (
            "AES-CBC-CTS (SP 800-38A Addendum, SP 800-140C 6.2.2.1) with HMAC-"
            "SHA-384-192 (truncated HMAC approved, FIPS 140-3 IG C.D); RFC 8009 KDF "
            "is SP 800-108 based (SP 800-140D 6.2.3)"
        ),
    },
    "aes256-gcm": {
        "status": "approved",
        "basis": "AES (FIPS 197) with SP 800-38A/C/D modes listed in SP 800-140C 6.2.2.1",
    },
    "blowfish": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "chacha20-poly1305": {
        "status": "non-approved",
        "basis": (
            "ChaCha20-Poly1305 is not listed in SP 800-140C 6.2.2 / 6.2.6 (absence "
            "across SP 800-140C and SP 800-140D)"
        ),
    },
    "curve25519-sha256": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "curve25519sha256": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "curve448-sha512": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "des": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "des-cbc-crc": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "des-cbc-md4": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "des-cbc-md5": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "dh-2048": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "dh-4096": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "dh-groupexchange": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group-exchange-sha1": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group-exchange-sha224": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group-exchange-sha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group-exchange-sha384": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group-exchange-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "group negotiated and not recorded; assumes an SP 800-56A Rev. 3 Appendix"
            " D safe-prime group >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group1-sha1": {
        "status": "non-approved",
        "basis": (
            "1024-bit Oakley group 2 (len(p) < 2048): disallowed (SP 800-131A Rev. 2 "
            "Table 4)"
        ),
    },
    "diffie-hellman-group1-sha256": {
        "status": "non-approved",
        "basis": (
            "1024-bit Oakley group 2 (len(p) < 2048): disallowed (SP 800-131A Rev. 2 "
            "Table 4)"
        ),
    },
    "diffie-hellman-group14-sha1": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group14-sha224": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group14-sha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "diffie-hellman-group15-sha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group15-sha384": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group15-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group16-sha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group16-sha384": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group16-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group17-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman-group18-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "diffie-hellman_group17-sha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group MODP-3072/4096/6144/8192 "
            "(RFC 3526 IDs 15-18)"
        ),
    },
    "dsa": {
        "status": "non-approved",
        "basis": (
            "DSA was removed from FIPS 186-5; no new approved-mode submissions after "
            "2024-02-05, verification legacy only (FIPS 140-3 IG C.K Resolution 1, 6)"
        ),
    },
    "dsa-nsec3-sha1": {
        "status": "non-approved",
        "basis": (
            "DSA was removed from FIPS 186-5; no new approved-mode submissions after "
            "2024-02-05, verification legacy only (FIPS 140-3 IG C.K Resolution 1, 6)"
        ),
    },
    "ec": {
        "status": "approved",
        "min_key_size": 224,
        "basis": (
            "ECDSA (FIPS 186-5 / SP 800-186, SP 800-140C 6.2.3.1); assumes an SP "
            "800-186 NIST curve, key size >= 224 (SP 800-131A Rev. 2 section 5)"
        ),
    },
    "ecc-gost": {
        "status": "non-approved",
        "basis": (
            "GOST and SM2 curves are not in SP 800-186 / SP 800-56A Rev. 3 Appendix D"
            " (absent from SP 800-140C/D)"
        ),
    },
    "ecdh-nistp256-kyber-512r3-sha256-d00": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "ecdh-nistp384-kyber-768r3-sha384-d00": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "ecdh-nistp521-kyber-1024r3-sha512-d00": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "ecdh-sha2-1.2.840.10045.3.1.1": {
        "status": "non-approved",
        "basis": (
            "P-192 (secp192r1) is not in SP 800-56A Rev. 3 Appendix D and len(n) < "
            "224 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "ecdh-sha2-1.2.840.10045.3.1.7": {
        "status": "approved",
        "basis": (
            "OID names secp224r1/secp384r1/secp521r1/secp256r1 (RFC 5480): "
            "P-224/384/521/256, SP 800-56A Rev. 3 Appendix D Table 24"
        ),
    },
    "ecdh-sha2-1.3.132.0.1": {
        "status": "non-approved",
        "basis": (
            "sect163k1 (K-163) is not in SP 800-56A Rev. 3 Appendix D and len(n) < "
            "224 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "ecdh-sha2-1.3.132.0.10": {
        "status": "non-approved",
        "basis": (
            "secp256k1 / Brainpool curves are not in SP 800-56A Rev. 3 Appendix D "
            "(text-searched, absent); allowed only under FIPS 140-3 IG C.A / D.F "
            "Scenario 3, not approved for key agreement (IG C.K Resolution 5)"
        ),
    },
    "ecdh-sha2-1.3.132.0.16": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-1.3.132.0.26": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-1.3.132.0.27": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-1.3.132.0.33": {
        "status": "approved",
        "basis": (
            "OID names secp224r1/secp384r1/secp521r1/secp256r1 (RFC 5480): "
            "P-224/384/521/256, SP 800-56A Rev. 3 Appendix D Table 24"
        ),
    },
    "ecdh-sha2-1.3.132.0.34": {
        "status": "approved",
        "basis": (
            "OID names secp224r1/secp384r1/secp521r1/secp256r1 (RFC 5480): "
            "P-224/384/521/256, SP 800-56A Rev. 3 Appendix D Table 24"
        ),
    },
    "ecdh-sha2-1.3.132.0.35": {
        "status": "approved",
        "basis": (
            "OID names secp224r1/secp384r1/secp521r1/secp256r1 (RFC 5480): "
            "P-224/384/521/256, SP 800-56A Rev. 3 Appendix D Table 24"
        ),
    },
    "ecdh-sha2-1.3.132.0.36": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-1.3.132.0.37": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-1.3.132.0.38": {
        "status": "approved",
        "basis": (
            "OID 1.3.132.0.38 = sect571k1 (RFC 5656 10.2): K-571, SP 800-56A Rev. 3 "
            "Appendix D Table 24"
        ),
    },
    "ecdh-sha2-4mhb+nbt3alasrq7mnb4cg==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-5pprsuqtiatjust5vznbjg==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-9uzncgwtlenscecza7v1mw==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-brainpoolp256r1": {
        "status": "non-approved",
        "basis": (
            "secp256k1 / Brainpool curves are not in SP 800-56A Rev. 3 Appendix D "
            "(text-searched, absent); allowed only under FIPS 140-3 IG C.A / D.F "
            "Scenario 3, not approved for key agreement (IG C.K Resolution 5)"
        ),
    },
    "ecdh-sha2-brainpoolp384r1": {
        "status": "non-approved",
        "basis": (
            "secp256k1 / Brainpool curves are not in SP 800-56A Rev. 3 Appendix D "
            "(text-searched, absent); allowed only under FIPS 140-3 IG C.A / D.F "
            "Scenario 3, not approved for key agreement (IG C.K Resolution 5)"
        ),
    },
    "ecdh-sha2-brainpoolp521r1": {
        "status": "non-approved",
        "basis": (
            "secp256k1 / Brainpool curves are not in SP 800-56A Rev. 3 Appendix D "
            "(text-searched, absent); allowed only under FIPS 140-3 IG C.A / D.F "
            "Scenario 3, not approved for key agreement (IG C.K Resolution 5)"
        ),
    },
    "ecdh-sha2-curve25519": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "ecdh-sha2-d3fefcjyoj/kfxgaylddya==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-h/ssxnlctrbh7i9atyeb3a==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-m/ftsamrv4j/wy6rvuak7a==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-mnvwcxaos1hgmhplvbc94w==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-nistb233": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-nistb409": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-nistk163": {
        "status": "non-approved",
        "basis": (
            "sect163k1 (K-163) is not in SP 800-56A Rev. 3 Appendix D and len(n) < "
            "224 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "ecdh-sha2-nistk233": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-nistk283": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-nistk409": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-nistp192": {
        "status": "non-approved",
        "basis": (
            "P-192 (secp192r1) is not in SP 800-56A Rev. 3 Appendix D and len(n) < "
            "224 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "ecdh-sha2-nistp224": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "ecdh-sha2-nistp256": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "ecdh-sha2-nistp384": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "ecdh-sha2-nistp521": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "ecdh-sha2-nistt571": {
        "status": "approved",
        "basis": (
            "binary NIST curve K-/B-233/283/409/571 in SP 800-56A Rev. 3 Appendix D "
            "Table 24 (deprecated, no scheduled transition: IG C.K Resolution 4); "
            "name-to-curve per RFC 5656 section 10"
        ),
    },
    "ecdh-sha2-qcbg5cn/jjsz7nber7enoa==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-qcfqamamghtzimt0z+tuzw==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-vqbg4qrpjxx1exzdv0gdwq==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-wiriu8tkjmz418smqlqtvq==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdh-sha2-zd/b3hu/71952arpug4ojq==": {
        "status": "non-approved",
        "basis": (
            "curve unidentified: RFC 5656 hashed-OID curve name not resolved to an SP"
            " 800-56A Rev. 3 Appendix D curve; conservative non-approved"
        ),
    },
    "ecdsa": {
        "status": "approved",
        "min_key_size": 224,
        "basis": (
            "ECDSA (FIPS 186-5 / SP 800-186, SP 800-140C 6.2.3.1); assumes an SP "
            "800-186 NIST curve, key size >= 224 (SP 800-131A Rev. 2 section 5)"
        ),
    },
    "ecdsa-sha2-nistp256": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsa-sha2-nistp384": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsa-with-sha256": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsa-with-sha384": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsa-with-sha512": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsap256sha256": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecdsap384sha384": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "ecmqv-sha2": {
        "status": "approved",
        "basis": (
            "ECC MQV schemes are in SP 800-56A Rev. 3 (SP 800-131A Rev. 2 Table 4: "
            "acceptable len(n) >= 224); curve not recorded, assumes an Appendix D "
            "curve"
        ),
    },
    "ed25519": {
        "status": "approved",
        "basis": (
            "EdDSA (Ed25519/Ed448) is in FIPS 186-5 and SP 800-186 (SP 800-140C "
            "6.2.3.1; IG C.K Additional Comment 8, 11)"
        ),
    },
    "ed448": {
        "status": "approved",
        "basis": (
            "EdDSA (Ed25519/Ed448) is in FIPS 186-5 and SP 800-186 (SP 800-140C "
            "6.2.3.1; IG C.K Additional Comment 8, 11)"
        ),
    },
    "eddsa": {
        "status": "approved",
        "basis": (
            "EdDSA (Ed25519/Ed448) is in FIPS 186-5 and SP 800-186 (SP 800-140C "
            "6.2.3.1; IG C.K Additional Comment 8, 11)"
        ),
    },
    "es256": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "es384": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "es512": {
        "status": "approved",
        "basis": (
            "ECDSA over NIST P-curve (FIPS 186-5, SP 800-186, SP 800-140C 6.2.3.1) "
            "with SHA-2"
        ),
    },
    "hashml-dsa-44": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "hashml-dsa-65": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "hashml-dsa-87": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-128f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-128s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-192f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-192s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-256f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-sha2-256s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-128f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-128s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-192f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-192s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-256f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hashslh-dsa-shake-256s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "hmac-md5": {
        "status": "non-approved",
        "basis": (
            "MD2/MD4/MD5 are not listed in SP 800-140C 6.2.4 (secure hash); SP "
            "800-131A Rev. 2 Table 8 lists only SHA-1/SHA-2/SHA-3"
        ),
    },
    "hmac-md5-96": {
        "status": "non-approved",
        "basis": (
            "MD2/MD4/MD5 are not listed in SP 800-140C 6.2.4 (secure hash); SP "
            "800-131A Rev. 2 Table 8 lists only SHA-1/SHA-2/SHA-3"
        ),
    },
    "hmac-sha1": {
        "status": "approved",
        "basis": (
            "HMAC-SHA-1 is a non-digital-signature use of SHA-1 (SP 800-131A Rev. 2 "
            "Table 8; Table 9 key length >= 112); truncation to 96 bits is approved "
            "(FIPS 140-3 IG C.D)"
        ),
    },
    "hmac-sha1-96": {
        "status": "approved",
        "basis": (
            "HMAC-SHA-1 is a non-digital-signature use of SHA-1 (SP 800-131A Rev. 2 "
            "Table 8; Table 9 key length >= 112); truncation to 96 bits is approved "
            "(FIPS 140-3 IG C.D)"
        ),
    },
    "hmac-sha2-256": {
        "status": "approved",
        "basis": (
            "HMAC with SHA-2 (SP 800-140C 6.2.6; SP 800-131A Rev. 2 Table 9, key "
            "length >= 112 bits)"
        ),
    },
    "hmac-sha2-512": {
        "status": "approved",
        "basis": (
            "HMAC with SHA-2 (SP 800-140C 6.2.6; SP 800-131A Rev. 2 Table 9, key "
            "length >= 112 bits)"
        ),
    },
    "hs256": {
        "status": "approved",
        "basis": (
            "HMAC with SHA-2 (SP 800-140C 6.2.6; SP 800-131A Rev. 2 Table 9, key "
            "length >= 112 bits)"
        ),
    },
    "hs384": {
        "status": "approved",
        "basis": (
            "HMAC with SHA-2 (SP 800-140C 6.2.6; SP 800-131A Rev. 2 Table 9, key "
            "length >= 112 bits)"
        ),
    },
    "hs512": {
        "status": "approved",
        "basis": (
            "HMAC with SHA-2 (SP 800-140C 6.2.6; SP 800-131A Rev. 2 Table 9, key "
            "length >= 112 bits)"
        ),
    },
    "kexalgocurve25519sha256": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "kexalgodh14sha1": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "SP 800-56A Rev. 3 Appendix D safe-prime group (MODP-2048 ID 14 / "
            "ffdhe2048 and larger); len(p) >= 2048 (SP 800-131A Rev. 2 Table 4)"
        ),
    },
    "kexalgodh1sha1": {
        "status": "non-approved",
        "basis": (
            "1024-bit Oakley group 2 (len(p) < 2048): disallowed (SP 800-131A Rev. 2 "
            "Table 4)"
        ),
    },
    "kexalgoecdh256": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "kexalgoecdh384": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "kexalgoecdh521": {
        "status": "approved",
        "basis": (
            "P-224/256/384/521 are SP 800-56A Rev. 3 Appendix D Table 24 curves "
            "(len(n) >= 224, SP 800-131A Rev. 2 Table 4); kexalgoecdh* assumed to be "
            "the NIST P-curve of that size"
        ),
    },
    "kexguess2": {
        "status": "non-approved",
        "basis": (
            "kexguess2 (kexguess2@matt.ucc.asn.au) is not a scheme in SP 800-56A/B/C "
            "or SP 800-140D 6.2.6 / 6.2.9"
        ),
    },
    "m383-sha384": {
        "status": "non-approved",
        "basis": (
            "M-383 / M-511 curves are not in SP 800-186 / SP 800-56A Rev. 3 Appendix "
            "D (FIPS 140-3 IG C.K Resolution 5)"
        ),
    },
    "m511-sha512": {
        "status": "non-approved",
        "basis": (
            "M-383 / M-511 curves are not in SP 800-186 / SP 800-56A Rev. 3 Appendix "
            "D (FIPS 140-3 IG C.K Resolution 5)"
        ),
    },
    "md2": {
        "status": "non-approved",
        "basis": (
            "MD2/MD4/MD5 are not listed in SP 800-140C 6.2.4 (secure hash); SP "
            "800-131A Rev. 2 Table 8 lists only SHA-1/SHA-2/SHA-3"
        ),
    },
    "md4": {
        "status": "non-approved",
        "basis": (
            "MD2/MD4/MD5 are not listed in SP 800-140C 6.2.4 (secure hash); SP "
            "800-131A Rev. 2 Table 8 lists only SHA-1/SHA-2/SHA-3"
        ),
    },
    "md5": {
        "status": "non-approved",
        "basis": (
            "MD2/MD4/MD5 are not listed in SP 800-140C 6.2.4 (secure hash); SP "
            "800-131A Rev. 2 Table 8 lists only SHA-1/SHA-2/SHA-3"
        ),
    },
    "md5withrsaencryption": {
        "status": "non-approved",
        "basis": "MD5 is not an approved hash (SP 800-140C 6.2.4)",
    },
    "ml-dsa-44": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "ml-dsa-65": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "ml-dsa-87": {
        "status": "approved",
        "basis": "ML-DSA / HashML-DSA (FIPS 204, SP 800-140C 6.2.3.1)",
    },
    "ml-kem-1024": {
        "status": "approved",
        "basis": (
            "ML-KEM (FIPS 203, SP 800-227; SP 800-140D 6.2.10; FIPS 140-3 IG D.S "
            "Scenario 1)"
        ),
    },
    "ml-kem-512": {
        "status": "approved",
        "basis": (
            "ML-KEM (FIPS 203, SP 800-227; SP 800-140D 6.2.10; FIPS 140-3 IG D.S "
            "Scenario 1)"
        ),
    },
    "ml-kem-768": {
        "status": "approved",
        "basis": (
            "ML-KEM (FIPS 203, SP 800-227; SP 800-140D 6.2.10; FIPS 140-3 IG D.S "
            "Scenario 1)"
        ),
    },
    "ml-kem-768+x25519": {
        "status": "non-approved",
        "basis": (
            "FIPS 140-3 IG D.S Scenario 2 requires an approved key combiner; IG D.S "
            "Additional Comment 8a names only the TLS 1.3 hybrids, so the SSH "
            "construction is not named"
        ),
    },
    "mlkem1024nistp384-sha384": {
        "status": "non-approved",
        "basis": (
            "FIPS 140-3 IG D.S Scenario 2 requires an approved key combiner; IG D.S "
            "Additional Comment 8a names only the TLS 1.3 hybrids, so the SSH "
            "construction is not named"
        ),
    },
    "mlkem768nistp256-sha256": {
        "status": "non-approved",
        "basis": (
            "FIPS 140-3 IG D.S Scenario 2 requires an approved key combiner; IG D.S "
            "Additional Comment 8a names only the TLS 1.3 hybrids, so the SSH "
            "construction is not named"
        ),
    },
    "mlkem768x25519-sha256": {
        "status": "non-approved",
        "basis": (
            "FIPS 140-3 IG D.S Scenario 2 requires an approved key combiner; IG D.S "
            "Additional Comment 8a names only the TLS 1.3 hybrids, so the SSH "
            "construction is not named"
        ),
    },
    "none": {
        "status": "non-approved",
        "basis": "no cryptographic protection: not an approved algorithm",
    },
    "ps256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "ps384": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "ps512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rc4": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "rc4-hmac": {
        "status": "non-approved",
        "basis": (
            "not listed in SP 800-140C 6.2.2 (block ciphers) nor any other SP "
            "800-140C/D section (DES withdrawn; Blowfish, RC4 never approved)"
        ),
    },
    "rs256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rs384": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rs512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa-1024": {
        "status": "non-approved",
        "min_key_size": 2048,
        "basis": (
            "RSA modulus < 2048 is disallowed for generation and legacy-verification "
            "only (SP 800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F)"
        ),
    },
    "rsa-2048": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa-3072": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa-4096": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa-kex": {
        "status": "non-approved",
        "basis": (
            "RSA key transport with PKCS#1 v1.5 padding is disallowed after "
            "2023-12-31 (SP 800-131A Rev. 2 Table 5)"
        ),
    },
    # The five rsa-pss rows (Phase 277 D-27) were written from FIPS 186-5 sections
    # 5.1 and 5.4 and SP 800-131A Rev. 2 Table 2, read on 2026-12-28 (reading
    # log: 277-evidence/fips-rsa-pss.md). The rest of this catalog was NOT re-read
    # that day, so ``last_verified`` above is unchanged.
    "rsa-pss": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSASSA-PSS is an approved RSA signature scheme (FIPS 186-5 section 5.4); "
            "modulus >= 2048 for signature generation and verification (FIPS 186-5 "
            "section 5.1; SP 800-131A Rev. 2 Table 2)"
        ),
    },
    "rsa-pss-1024": {
        "status": "non-approved",
        "min_key_size": 2048,
        "basis": (
            "RSASSA-PSS (FIPS 186-5 section 5.4) with a modulus below 2048: FIPS 186-5 "
            "section 5.1 requires >= 2048; SP 800-131A Rev. 2 Table 2 lists 1024 <= "
            "len(n) < 2048 as legacy use for verification only and disallows "
            "generation"
        ),
    },
    "rsa-pss-2048": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSASSA-PSS is an approved RSA signature scheme (FIPS 186-5 section 5.4); "
            "modulus >= 2048 for signature generation and verification (FIPS 186-5 "
            "section 5.1; SP 800-131A Rev. 2 Table 2)"
        ),
    },
    "rsa-pss-3072": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSASSA-PSS is an approved RSA signature scheme (FIPS 186-5 section 5.4); "
            "modulus >= 2048 for signature generation and verification (FIPS 186-5 "
            "section 5.1; SP 800-131A Rev. 2 Table 2)"
        ),
    },
    "rsa-pss-4096": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSASSA-PSS is an approved RSA signature scheme (FIPS 186-5 section 5.4); "
            "modulus >= 2048 for signature generation and verification (FIPS 186-5 "
            "section 5.1; SP 800-131A Rev. 2 Table 2)"
        ),
    },
    "rsa-sha2-256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa-sha2-512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsa1024-sha1": {
        "status": "non-approved",
        "min_key_size": 2048,
        "basis": (
            "RSA modulus 1024 (< 2048, IG C.F) and SHA-1 signature (SP 800-131A Rev. "
            "2 Table 8)"
        ),
    },
    "rsa2048-sha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RFC 4432 RSA key transport with RSAES-OAEP/SHA-256 is an SP 800-56B "
            "scheme (SP 800-131A Rev. 2 Table 5: acceptable for len(n) >= 2048; SP "
            "800-140D 6.2.6 / 6.2.9.2)"
        ),
    },
    "rsamd5": {
        "status": "non-approved",
        "basis": "MD5 is not an approved hash (SP 800-140C 6.2.4)",
    },
    "rsasha1": {
        "status": "non-approved",
        "basis": (
            "RSA signature over SHA-1: SHA-1 digital-signature generation is "
            "disallowed (SP 800-131A Rev. 2 Table 8)"
        ),
    },
    "rsasha1-nsec3-sha1": {
        "status": "non-approved",
        "basis": (
            "RSA signature over SHA-1: SHA-1 digital-signature generation is "
            "disallowed (SP 800-131A Rev. 2 Table 8)"
        ),
    },
    "rsasha256": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "rsasha512": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "sha-1": {
        "status": "approved",
        "basis": (
            "SHA-1 non-digital-signature use only: SP 800-131A Rev. 2 Table 8 "
            "acceptable for applications that do not require collision resistance; "
            "signature use is disallowed (see the *-sha1 signature rows)"
        ),
    },
    "sha-256": {
        "status": "approved",
        "basis": (
            "SHA-2 (FIPS 180-4), SP 800-131A Rev. 2 Table 8: acceptable for all hash "
            "function applications; SP 800-140C 6.2.4.1"
        ),
    },
    "sha-384": {
        "status": "approved",
        "basis": (
            "SHA-2 (FIPS 180-4), SP 800-131A Rev. 2 Table 8: acceptable for all hash "
            "function applications; SP 800-140C 6.2.4.1"
        ),
    },
    "sha-512": {
        "status": "approved",
        "basis": (
            "SHA-2 (FIPS 180-4), SP 800-131A Rev. 2 Table 8: acceptable for all hash "
            "function applications; SP 800-140C 6.2.4.1"
        ),
    },
    "sha1": {
        "status": "approved",
        "basis": (
            "SHA-1 non-digital-signature use only: SP 800-131A Rev. 2 Table 8 "
            "acceptable for applications that do not require collision resistance; "
            "signature use is disallowed (see the *-sha1 signature rows)"
        ),
    },
    "sha1withrsaencryption": {
        "status": "non-approved",
        "basis": (
            "RSA signature over SHA-1: SHA-1 digital-signature generation is "
            "disallowed (SP 800-131A Rev. 2 Table 8)"
        ),
    },
    "sha256withrsaencryption": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "sha384withrsaencryption": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "sha512withrsaencryption": {
        "status": "approved",
        "min_key_size": 2048,
        "basis": (
            "RSA signatures (FIPS 186-5, SP 800-140C 6.2.3.1): modulus >= 2048 (SP "
            "800-131A Rev. 2 Table 5; FIPS 140-3 IG C.F); SHA-2 digest"
        ),
    },
    "sk-ssh-ed25519": {
        "status": "approved",
        "basis": (
            "EdDSA (Ed25519/Ed448) is in FIPS 186-5 and SP 800-186 (SP 800-140C "
            "6.2.3.1; IG C.K Additional Comment 8, 11)"
        ),
    },
    "slh-dsa-128": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-192": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-256": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-128f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-128s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-192f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-192s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-256f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-sha2-256s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-128f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-128s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-192f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-192s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-256f": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "slh-dsa-shake-256s": {
        "status": "approved",
        "basis": "SLH-DSA / HashSLH-DSA (FIPS 205, SP 800-140C 6.2.3.1)",
    },
    "sm2kep-sha2-nistp256": {
        "status": "non-approved",
        "basis": (
            "GOST and SM2 curves are not in SP 800-186 / SP 800-56A Rev. 3 Appendix D"
            " (absent from SP 800-140C/D)"
        ),
    },
    "sntrup761x25519": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "sntrup761x25519-sha512": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "ssh-dss": {
        "status": "non-approved",
        "basis": (
            "DSA was removed from FIPS 186-5; no new approved-mode submissions after "
            "2024-02-05, verification legacy only (FIPS 140-3 IG C.K Resolution 1, 6)"
        ),
    },
    "ssh-ed25519": {
        "status": "approved",
        "basis": (
            "EdDSA (Ed25519/Ed448) is in FIPS 186-5 and SP 800-186 (SP 800-140C "
            "6.2.3.1; IG C.K Additional Comment 8, 11)"
        ),
    },
    "ssh-rsa": {
        "status": "non-approved",
        "basis": (
            "RSA signature over SHA-1: SHA-1 digital-signature generation is "
            "disallowed (SP 800-131A Rev. 2 Table 8)"
        ),
    },
    "x25519": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
    "x25519-kyber-512r3-sha256-d00": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "x25519-kyber512-sha512": {
        "status": "non-approved",
        "basis": (
            "not FIPS 203 ML-KEM (sntrup761 / Kyber round-3 draft), so IG D.S "
            "Scenario 1 and 2 cannot apply (approved ML-KEM algorithms are ML-"
            "KEM-512/768/1024 only)"
        ),
    },
    "x25519mlkem768": {
        "status": "approved",
        "basis": (
            "TLS 1.3 hybrid KEM-Hybrid: FIPS 140-3 IG D.S Scenario 2 and Additional "
            "Comment 8a name X25519MLKEM768 (TLS 1.3 KDF as approved combiner); "
            "approved when the module claims it"
        ),
    },
    "x448": {
        "status": "non-approved",
        "basis": (
            "X25519/X448 key agreement is not compliant with SP 800-56A Rev. 3 (FIPS "
            "140-3 IG C.K Resolution 5)"
        ),
    },
}


def staleness_days(today: datetime.date | None = None) -> int:
    """Days since ``last_verified`` (``today`` defaults to the override-aware date)."""
    if today is None:
        today = resolve_today("fips_approved")
    verified = datetime.date.fromisoformat(FIPS_APPROVED_TABLE_META["last_verified"])
    return (today - verified).days


def is_fips_approved_table_stale(today: datetime.date | None = None) -> bool:
    """True when the table is older than ``STALENESS_THRESHOLD_DAYS`` (strict ``>``)."""
    return staleness_days(today) > STALENESS_THRESHOLD_DAYS


def fips_status(name: str, key_size: int | None = None) -> str:
    """Return ``approved``, ``non-approved`` or ``unknown`` for an algorithm name.

    ``unknown`` means the table has no row for the name (D-04); it is never a
    FIPS judgement. A row that declares ``min_key_size`` reads ``non-approved``
    when the effective key size (the ``key_size`` argument, else the size parsed
    from a ``<family>-<size>`` name) is below it.
    """
    resolved = resolve_algorithm_key(name)
    if resolved is None:
        return STATUS_UNKNOWN
    size_match = _SIZED_FAMILY_RE.fullmatch(resolved)
    row = FIPS_APPROVED.get(resolved)
    if row is None and size_match is not None:
        row = FIPS_APPROVED.get(size_match.group(1))
    if row is None:
        return STATUS_UNKNOWN
    effective = key_size
    if effective is None and size_match is not None:
        effective = int(size_match.group(2))
    minimum = row.get("min_key_size")
    if minimum is not None and effective is not None and effective < minimum:
        return STATUS_NON_APPROVED
    return row["status"]


# Worst verdict wins when one name stands for several keys (263 review CR-02).
FIPS_STATUS_RANK: dict[str, int] = {
    STATUS_APPROVED: 0,
    STATUS_UNKNOWN: 1,
    STATUS_NON_APPROVED: 2,
}

