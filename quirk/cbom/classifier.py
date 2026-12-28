"""Algorithm classifier — maps raw algorithm strings to CycloneDX CryptoPrimitive
enum values and NIST PQC quantum security levels.

Usage::

    from quirk.cbom.classifier import classify_algorithm, quantum_safety_label

    primitive, nist_level, classical_level = classify_algorithm("RSA")
    # -> (CryptoPrimitive.PKE, 0, 112)

    label = quantum_safety_label(nist_level)
    # -> "quantum-vulnerable"
"""
from __future__ import annotations

import re
from enum import Enum

from cyclonedx.model.crypto import CryptoPrimitive


class QuantumSafety(str, Enum):
    """Human-readable quantum safety classification."""

    QUANTUM_VULNERABLE = "quantum-vulnerable"
    QUANTUM_SAFE = "quantum-safe"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


def quantum_safety_label(nist_level: int | None) -> str:
    """Translate a NIST PQC security level to a human-readable label.

    Args:
        nist_level: Integer NIST security level (0 = quantum-vulnerable,
                    1+ = quantum-safe, None = unknown).

    Returns:
        One of "quantum-vulnerable", "quantum-safe", or "unknown".
    """
    if nist_level is None:
        return QuantumSafety.UNKNOWN.value
    if nist_level == 0:
        return QuantumSafety.QUANTUM_VULNERABLE.value
    return QuantumSafety.QUANTUM_SAFE.value


# ---------------------------------------------------------------------------
# Master algorithm lookup table
# Key: normalized algorithm name (lowercase, vendor suffix stripped)
# Value: (CryptoPrimitive, nist_quantum_security_level, classical_security_level)
# ---------------------------------------------------------------------------

_ALGORITHM_TABLE: dict[str, tuple[CryptoPrimitive, int | None, int | None]] = {
    # ------------------------------------------------------------------
    # SSH KEX algorithms (raw ssh-audit strings)
    # ------------------------------------------------------------------
    "curve25519-sha256": (CryptoPrimitive.KEY_AGREE, 0, 128),
    "ecdh-sha2-nistp256": (CryptoPrimitive.KEY_AGREE, 0, 128),
    "ecdh-sha2-nistp384": (CryptoPrimitive.KEY_AGREE, 0, 192),
    "ecdh-sha2-nistp521": (CryptoPrimitive.KEY_AGREE, 0, 256),
    "diffie-hellman-group14-sha256": (CryptoPrimitive.KEY_AGREE, 0, 112),
    "diffie-hellman-group14-sha1": (CryptoPrimitive.KEY_AGREE, 0, 112),
    "diffie-hellman-group16-sha512": (CryptoPrimitive.KEY_AGREE, 0, 128),
    "diffie-hellman-group-exchange-sha256": (CryptoPrimitive.KEY_AGREE, 0, 112),
    "sntrup761x25519-sha512": (CryptoPrimitive.KEM, 3, 128),
    "mlkem768x25519-sha256": (CryptoPrimitive.KEM, 3, 192),
    # Phase 90 PQC-02 alias — NIST-standardized NamedGroup-4588 name observed by
    # the raw openssl s_client probe (D-02).  Maps to the same KEM/NIST-L3 entry.
    "x25519mlkem768": (CryptoPrimitive.KEM, 3, 192),
    # Hybrid post-quantum SSH KEX names from ssh-audit's own algorithm
    # database (ssh_audit/ssh2_kexdb.py, ssh-audit 3.x, the version QU.I.R.K.
    # drives). The mlkem*nistp* names are the IETF sshm ML-KEM hybrid draft
    # (ML-KEM-768 = NIST category 3, ML-KEM-1024 = category 5, FIPS 203). The
    # Kyber names are pre-standard round-3 Kyber drafts (Kyber-512/768/1024 =
    # category 1/3/5). Vendor suffixes (@amazon.com, @openquantumsafe.org) are
    # stripped before lookup. Classical level = the stronger component, as for
    # mlkem768x25519-sha256 above. Code review WR-01.
    "mlkem768nistp256-sha256": (CryptoPrimitive.KEM, 3, 192),
    "mlkem1024nistp384-sha384": (CryptoPrimitive.KEM, 5, 256),
    "x25519-kyber-512r3-sha256-d00": (CryptoPrimitive.KEM, 1, 128),
    "x25519-kyber512-sha512": (CryptoPrimitive.KEM, 1, 128),
    "ecdh-nistp256-kyber-512r3-sha256-d00": (CryptoPrimitive.KEM, 1, 128),
    "ecdh-nistp384-kyber-768r3-sha384-d00": (CryptoPrimitive.KEM, 3, 192),
    "ecdh-nistp521-kyber-1024r3-sha512-d00": (CryptoPrimitive.KEM, 5, 256),
    # Weak SSH KEX algorithms (ssh-weak profile — Phase 88 SCORE-CBOM-01)
    "diffie-hellman-group1-sha1": (CryptoPrimitive.KEY_AGREE, 0, 80),
    # Classical SSH KEX names from ssh-audit's algorithm database (code
    # review WR-05). GENERATED, not hand-picked, from ssh-audit 3.9.0
    # ssh_audit/ssh2_kexdb.py, SSH2_KexDB.get_db()["kex"]: every name that
    # carries WARN_NOT_PQ_SAFE ("does not provide protection against
    # post-quantum attacks") and no post-quantum/hybrid note, minus wildcard
    # gss-*-* patterns and names already listed above. The key is the name
    # with its vendor suffix stripped and lowercased, as classify_algorithm
    # looks it up. Level 0 (Shor-breakable); the classical level is left
    # unknown (None) because the database does not give one. RFC 4432 RSA key
    # transport (rsa*-sha*) is PKE, everything else KEY_AGREE.
    # tests/test_classifier_ssh_audit_kexdb_255.py re-checks this against the
    # installed ssh-audit.
    "curve25519sha256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "curve448-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group14-sha224": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group15-sha256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group15-sha384": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group15-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group16-sha256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group16-sha384": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group17-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman_group17-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group18-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group1-sha256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group-exchange-sha1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group-exchange-sha224": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group-exchange-sha384": (CryptoPrimitive.KEY_AGREE, 0, None),
    "diffie-hellman-group-exchange-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.2.840.10045.3.1.1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.2.840.10045.3.1.7": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.10": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.16": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.26": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.27": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.33": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.34": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.35": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.36": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.37": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-1.3.132.0.38": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-4mhb+nbt3alasrq7mnb4cg==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-5pprsuqtiatjust5vznbjg==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-9uzncgwtlenscecza7v1mw==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-brainpoolp256r1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-brainpoolp384r1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-brainpoolp521r1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-curve25519": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-d3fefcjyoj/kfxgaylddya==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-h/ssxnlctrbh7i9atyeb3a==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-m/ftsamrv4j/wy6rvuak7a==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-mnvwcxaos1hgmhplvbc94w==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistb233": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistb409": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistk163": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistk233": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistk283": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistk409": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistp192": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistp224": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-nistt571": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-qcbg5cn/jjsz7nber7enoa==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-qcfqamamghtzimt0z+tuzw==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-vqbg4qrpjxx1exzdv0gdwq==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-wiriu8tkjmz418smqlqtvq==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecdh-sha2-zd/b3hu/71952arpug4ojq==": (CryptoPrimitive.KEY_AGREE, 0, None),
    "ecmqv-sha2": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgocurve25519sha256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgodh14sha1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgodh1sha1": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgoecdh256": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgoecdh384": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexalgoecdh521": (CryptoPrimitive.KEY_AGREE, 0, None),
    "kexguess2": (CryptoPrimitive.KEY_AGREE, 0, None),
    "m383-sha384": (CryptoPrimitive.KEY_AGREE, 0, None),
    "m511-sha512": (CryptoPrimitive.KEY_AGREE, 0, None),
    "rsa1024-sha1": (CryptoPrimitive.PKE, 0, None),
    "rsa2048-sha256": (CryptoPrimitive.PKE, 0, None),
    "sm2kep-sha2-nistp256": (CryptoPrimitive.KEY_AGREE, 0, None),
    # ------------------------------------------------------------------
    # SSH host key algorithms
    # ------------------------------------------------------------------
    "ssh-rsa": (CryptoPrimitive.SIGNATURE, 0, 112),
    "rsa-sha2-256": (CryptoPrimitive.SIGNATURE, 0, 112),
    "rsa-sha2-512": (CryptoPrimitive.SIGNATURE, 0, 112),
    "ecdsa-sha2-nistp256": (CryptoPrimitive.SIGNATURE, 0, 128),
    "ecdsa-sha2-nistp384": (CryptoPrimitive.SIGNATURE, 0, 192),
    "ssh-ed25519": (CryptoPrimitive.SIGNATURE, 0, 128),
    "sk-ssh-ed25519": (CryptoPrimitive.SIGNATURE, 0, 128),
    # Weak SSH host key algorithms (ssh-weak profile — Phase 88 SCORE-CBOM-01)
    "ssh-dss": (CryptoPrimitive.SIGNATURE, 0, 80),
    # ------------------------------------------------------------------
    # SSH enc (symmetric cipher) algorithms
    # ------------------------------------------------------------------
    "aes128-ctr": (CryptoPrimitive.BLOCK_CIPHER, 1, 128),
    "aes192-ctr": (CryptoPrimitive.BLOCK_CIPHER, 1, 192),
    "aes256-ctr": (CryptoPrimitive.BLOCK_CIPHER, 1, 256),
    "aes128-gcm": (CryptoPrimitive.AE, 1, 128),
    "aes256-gcm": (CryptoPrimitive.AE, 1, 256),
    "chacha20-poly1305": (CryptoPrimitive.AE, 1, 256),
    # ------------------------------------------------------------------
    # SSH MAC algorithms
    # ------------------------------------------------------------------
    "hmac-sha2-256": (CryptoPrimitive.HASH, 0, 128),
    "hmac-sha2-512": (CryptoPrimitive.HASH, 2, 256),
    "hmac-sha1": (CryptoPrimitive.HASH, 0, 80),
    # Weak SSH MAC algorithms (ssh-weak profile — Phase 88 SCORE-CBOM-01)
    "hmac-md5": (CryptoPrimitive.HASH, 0, 64),
    "hmac-md5-96": (CryptoPrimitive.HASH, 0, 64),
    "hmac-sha1-96": (CryptoPrimitive.HASH, 0, 80),
    # ------------------------------------------------------------------
    # CycloneDX canonical names (used by builder for cert/TLS decomposition)
    # ------------------------------------------------------------------
    "rsa": (CryptoPrimitive.PKE, 0, 112),
    "rsa-1024": (CryptoPrimitive.PKE, 0, 80),     # RSA with 1024-bit modulus — deprecated
    "rsa-2048": (CryptoPrimitive.PKE, 0, 112),    # RSA with 2048-bit modulus — quantum-vulnerable
    "rsa-3072": (CryptoPrimitive.PKE, 0, 128),    # RSA with 3072-bit modulus — quantum-vulnerable
    "rsa-4096": (CryptoPrimitive.PKE, 0, 152),    # RSA with 4096-bit modulus — quantum-vulnerable
    # RSA-PSS certificate key (id-RSASSA-PSS, Phase 277 D-27). The scanners name a
    # leaf RSA-PSS when its SubjectPublicKeyInfo algorithm is id-RSASSA-PSS. Such a
    # key can only sign (FIPS 186-5 section 5.1: a signature key pair is not used
    # for key establishment), so the primitive is SIGNATURE, like ps256; the
    # quantum and classical levels equal the RSA rows of the same modulus size.
    "rsa-pss": (CryptoPrimitive.SIGNATURE, 0, 112),
    "rsa-pss-1024": (CryptoPrimitive.SIGNATURE, 0, 80),
    "rsa-pss-2048": (CryptoPrimitive.SIGNATURE, 0, 112),
    "rsa-pss-3072": (CryptoPrimitive.SIGNATURE, 0, 128),
    "rsa-pss-4096": (CryptoPrimitive.SIGNATURE, 0, 152),
    # RSA key transport (cipher-suite key-exchange). Emitted by builder _KEX_MAP
    # as "RSA-kex" (Phase 73 D-08/WR-12) to disambiguate from cert-signature RSA.
    # Public-key key transport — Shor-breakable; RSA-2048 baseline security.
    "rsa-kex": (CryptoPrimitive.PKE, 0, 112),
    "ecdsa": (CryptoPrimitive.SIGNATURE, 0, 128),
    "ec": (CryptoPrimitive.SIGNATURE, 0, 128),
    "ed25519": (CryptoPrimitive.SIGNATURE, 0, 128),
    "ed448": (CryptoPrimitive.SIGNATURE, 0, 224),
    "dsa": (CryptoPrimitive.SIGNATURE, 0, 112),
    "dh-2048": (CryptoPrimitive.KEY_AGREE, 0, 112),
    "dh-4096": (CryptoPrimitive.KEY_AGREE, 0, 128),
    "dh-groupexchange": (CryptoPrimitive.KEY_AGREE, 0, 112),
    "x25519": (CryptoPrimitive.KEY_AGREE, 0, 128),
    "x448": (CryptoPrimitive.KEY_AGREE, 0, 224),
    "aes-256-gcm": (CryptoPrimitive.AE, 1, 256),
    "aes-128-gcm": (CryptoPrimitive.AE, 1, 128),
    "aes-256-ccm-8": (CryptoPrimitive.AE, 1, 256),
    "aes-128-ccm-8": (CryptoPrimitive.AE, 1, 128),
    "aes-256-ccm": (CryptoPrimitive.AE, 1, 256),
    "aes-128-ccm": (CryptoPrimitive.AE, 1, 128),
    "aes-256-cbc": (CryptoPrimitive.BLOCK_CIPHER, 3, 256),
    "aes-128-cbc": (CryptoPrimitive.BLOCK_CIPHER, 1, 128),
    # Bare AES key-specs (used by DAR/storage scanners — raw key material name)
    "aes-128": (CryptoPrimitive.BLOCK_CIPHER, 1, 128),
    "aes-192": (CryptoPrimitive.BLOCK_CIPHER, 1, 192),
    "aes-256": (CryptoPrimitive.BLOCK_CIPHER, 1, 256),
    # chacha20-poly1305 already present above (SSH enc form without hyphen variant)
    "3des": (CryptoPrimitive.BLOCK_CIPHER, 0, 112),
    "des": (CryptoPrimitive.BLOCK_CIPHER, 0, 56),           # DES — deprecated
    "blowfish": (CryptoPrimitive.BLOCK_CIPHER, 0, 128),     # Blowfish — deprecated
    "rc4": (CryptoPrimitive.STREAM_CIPHER, 0, 128),         # RC4 — deprecated
    "md5": (CryptoPrimitive.HASH, 0, 64),                   # MD5 — deprecated
    "md4": (CryptoPrimitive.HASH, 0, 64),                   # MD4 — deprecated
    # MD2 — deprecated. The TLS leaf-certificate helper names an MD2-signed
    # certificate's signature hash "md2" (md2WithRSAEncryption).
    "md2": (CryptoPrimitive.HASH, 0, 64),
    "aes": (CryptoPrimitive.BLOCK_CIPHER, 1, 128),          # bare AES (unspecified key size)
    "sha-1": (CryptoPrimitive.HASH, 0, 80),
    "sha-256": (CryptoPrimitive.HASH, 0, 128),
    "sha-384": (CryptoPrimitive.HASH, 2, 192),
    "sha-512": (CryptoPrimitive.HASH, 2, 256),
    # ------------------------------------------------------------------
    # JWT / JOSE algorithms (RFC 7518)
    # ------------------------------------------------------------------
    "rs256": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA PKCS1 + SHA-256
    "rs384": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA PKCS1 + SHA-384
    "rs512": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA PKCS1 + SHA-512
    "es256": (CryptoPrimitive.SIGNATURE, 0, 128),   # ECDSA P-256
    "es384": (CryptoPrimitive.SIGNATURE, 0, 192),   # ECDSA P-384
    "es512": (CryptoPrimitive.SIGNATURE, 0, 256),   # ECDSA P-521
    "hs256": (CryptoPrimitive.MAC, 0, 128),         # HMAC-SHA256
    "hs384": (CryptoPrimitive.MAC, 0, 192),         # HMAC-SHA384
    "hs512": (CryptoPrimitive.MAC, 0, 256),         # HMAC-SHA512
    "ps256": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA-PSS + SHA-256
    "ps384": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA-PSS + SHA-384
    "ps512": (CryptoPrimitive.SIGNATURE, 0, 112),   # RSA-PSS + SHA-512
    "eddsa": (CryptoPrimitive.SIGNATURE, 0, 128),   # EdDSA (Ed25519/Ed448)
    "none": (CryptoPrimitive.UNKNOWN, 0, 0),        # alg:none — critical vulnerability
    # ------------------------------------------------------------------
    # NIST PQC standards (FIPS 203 / 204 / 205)
    # ------------------------------------------------------------------
    "ml-kem-512": (CryptoPrimitive.KEM, 1, 128),
    "ml-kem-768": (CryptoPrimitive.KEM, 3, 192),
    "ml-kem-1024": (CryptoPrimitive.KEM, 5, 256),
    "ml-dsa-44": (CryptoPrimitive.SIGNATURE, 2, 128),
    "ml-dsa-65": (CryptoPrimitive.SIGNATURE, 3, 192),
    "ml-dsa-87": (CryptoPrimitive.SIGNATURE, 5, 256),
    "slh-dsa-128": (CryptoPrimitive.SIGNATURE, 1, 128),
    "slh-dsa-192": (CryptoPrimitive.SIGNATURE, 3, 192),
    "slh-dsa-256": (CryptoPrimitive.SIGNATURE, 5, 256),
    # FIPS 205 SLH-DSA parameter-set names as registered in the NIST CSOR
    # sigAlgs arc (emitted by the TLS leaf-certificate helper). Security
    # categories 1/3/5 for the 128/192/256 sets; "s"/"f" (small/fast) share them.
    "slh-dsa-sha2-128s":        (CryptoPrimitive.SIGNATURE, 1, 128),
    "slh-dsa-sha2-128f":        (CryptoPrimitive.SIGNATURE, 1, 128),
    "slh-dsa-sha2-192s":        (CryptoPrimitive.SIGNATURE, 3, 192),
    "slh-dsa-sha2-192f":        (CryptoPrimitive.SIGNATURE, 3, 192),
    "slh-dsa-sha2-256s":        (CryptoPrimitive.SIGNATURE, 5, 256),
    "slh-dsa-sha2-256f":        (CryptoPrimitive.SIGNATURE, 5, 256),
    "slh-dsa-shake-128s":       (CryptoPrimitive.SIGNATURE, 1, 128),
    "slh-dsa-shake-128f":       (CryptoPrimitive.SIGNATURE, 1, 128),
    "slh-dsa-shake-192s":       (CryptoPrimitive.SIGNATURE, 3, 192),
    "slh-dsa-shake-192f":       (CryptoPrimitive.SIGNATURE, 3, 192),
    "slh-dsa-shake-256s":       (CryptoPrimitive.SIGNATURE, 5, 256),
    "slh-dsa-shake-256f":       (CryptoPrimitive.SIGNATURE, 5, 256),
    # HashML-DSA (FIPS 204 pre-hash) shares the ML-DSA parameter sets.
    "hashml-dsa-44": (CryptoPrimitive.SIGNATURE, 2, 128),
    "hashml-dsa-65": (CryptoPrimitive.SIGNATURE, 3, 192),
    "hashml-dsa-87": (CryptoPrimitive.SIGNATURE, 5, 256),
    # HashSLH-DSA (FIPS 205 pre-hash): same level as the SLH-DSA set it uses;
    # the pre-hash function is fixed per set, so the set name is the key.
    "hashslh-dsa-sha2-128s":    (CryptoPrimitive.SIGNATURE, 1, 128),
    "hashslh-dsa-sha2-128f":    (CryptoPrimitive.SIGNATURE, 1, 128),
    "hashslh-dsa-sha2-192s":    (CryptoPrimitive.SIGNATURE, 3, 192),
    "hashslh-dsa-sha2-192f":    (CryptoPrimitive.SIGNATURE, 3, 192),
    "hashslh-dsa-sha2-256s":    (CryptoPrimitive.SIGNATURE, 5, 256),
    "hashslh-dsa-sha2-256f":    (CryptoPrimitive.SIGNATURE, 5, 256),
    "hashslh-dsa-shake-128s":   (CryptoPrimitive.SIGNATURE, 1, 128),
    "hashslh-dsa-shake-128f":   (CryptoPrimitive.SIGNATURE, 1, 128),
    "hashslh-dsa-shake-192s":   (CryptoPrimitive.SIGNATURE, 3, 192),
    "hashslh-dsa-shake-192f":   (CryptoPrimitive.SIGNATURE, 3, 192),
    "hashslh-dsa-shake-256s":   (CryptoPrimitive.SIGNATURE, 5, 256),
    "hashslh-dsa-shake-256f":   (CryptoPrimitive.SIGNATURE, 5, 256),
    "sntrup761x25519": (CryptoPrimitive.KEM, 3, 128),
    "ml-kem-768+x25519": (CryptoPrimitive.KEM, 3, 192),
    # ------------------------------------------------------------------
    # DNSSEC algorithms. Row names follow the IANA DNSSEC algorithm registry;
    # RFC 8624 / RFC 9905 give their *operational* status (MUST NOT /
    # RECOMMENDED for signing). That status is not a post-quantum rating: the
    # level column here is the NIST PQC security level, and every DNSSEC
    # public-key algorithm (RSA, DSA, ECDSA, GOST-EC, EdDSA) is Shor-breakable,
    # so all are level 0 (Phase 255 D-01/D-02). Classical level stays None
    # where the key size is not part of the algorithm name.
    # ------------------------------------------------------------------
    "rsamd5":             (CryptoPrimitive.PKE, 0, None),        # DNSSEC alg 1 — MUST NOT
    "rsasha1":            (CryptoPrimitive.PKE, 0, None),        # DNSSEC alg 5 — MUST NOT
    "dsa-nsec3-sha1":     (CryptoPrimitive.SIGNATURE, 0, None),  # DNSSEC alg 6 — MUST NOT
    "rsasha1-nsec3-sha1": (CryptoPrimitive.PKE, 0, None),        # DNSSEC alg 7 — MUST NOT
    "rsasha256":          (CryptoPrimitive.PKE, 0, None),        # DNSSEC alg 8 — quantum-vulnerable
    "rsasha512":          (CryptoPrimitive.PKE, 0, None),        # DNSSEC alg 10 — quantum-vulnerable
    "ecc-gost":           (CryptoPrimitive.SIGNATURE, 0, None),  # DNSSEC alg 12 — MUST NOT
    "ecdsap256sha256":    (CryptoPrimitive.SIGNATURE, 0, 128),   # DNSSEC alg 13 — quantum-vulnerable
    "ecdsap384sha384":    (CryptoPrimitive.SIGNATURE, 0, 192),   # DNSSEC alg 14 — quantum-vulnerable
    # Note: "dsa", "ed25519", "ed448" already present above
    # ------------------------------------------------------------------
    # SAML / OIDC algorithm identifiers
    # ------------------------------------------------------------------
    # SAML XML algorithm URI shortened form (cert_pubkey_alg="SHA1" for SHA-1 URI findings)
    "sha1":   (CryptoPrimitive.HASH, None, None),        # SHA-1 deprecated — quantum-vulnerable hash
    # ------------------------------------------------------------------
    # X.509 certificate signature algorithm OIDs (RFC 4055 / RFC 5754)
    # Surfaced by build_cbom() certificate signature decomposition.
    # ------------------------------------------------------------------
    "md5withrsaencryption":    (CryptoPrimitive.SIGNATURE, 0, 64),   # RFC 3279 — deprecated
    "sha1withrsaencryption":   (CryptoPrimitive.SIGNATURE, 0, 80),   # RFC 3279 — deprecated
    "sha256withrsaencryption": (CryptoPrimitive.SIGNATURE, 0, 112),  # RFC 4055
    "sha384withrsaencryption": (CryptoPrimitive.SIGNATURE, 0, 112),  # RFC 4055
    "sha512withrsaencryption": (CryptoPrimitive.SIGNATURE, 0, 112),  # RFC 4055
    "ecdsa-with-sha256":       (CryptoPrimitive.SIGNATURE, 0, 128),  # RFC 5754
    "ecdsa-with-sha384":       (CryptoPrimitive.SIGNATURE, 0, 192),  # RFC 5754
    "ecdsa-with-sha512":       (CryptoPrimitive.SIGNATURE, 0, 256),  # RFC 5754
    # Note: OIDC JWT algorithm names (rs256, ps256, es256, eddsa, etc.) already present
    # in the JWT/JOSE section above — SAML/OIDC reuse the same algorithm strings
    # ------------------------------------------------------------------
    # Kerberos encryption types (RFC 4120 / RFC 3962 / RFC 8009)
    # ------------------------------------------------------------------
    "des-cbc-crc":                (CryptoPrimitive.BLOCK_CIPHER, None, None),   # etype 1 -- deprecated
    "des-cbc-md4":                (CryptoPrimitive.BLOCK_CIPHER, None, None),   # etype 2 -- deprecated
    "des-cbc-md5":                (CryptoPrimitive.BLOCK_CIPHER, None, None),   # etype 3 -- deprecated
    "aes128-cts-hmac-sha1-96":    (CryptoPrimitive.BLOCK_CIPHER, 0, 128),       # etype 17 -- quantum-vulnerable (Grover)
    "aes256-cts-hmac-sha1-96":    (CryptoPrimitive.BLOCK_CIPHER, 1, 256),       # etype 18 -- quantum-safe
    "aes256-cts-hmac-sha384-192": (CryptoPrimitive.BLOCK_CIPHER, 1, 256),       # etype 20 -- quantum-safe (RFC 8009)
    "rc4-hmac":                   (CryptoPrimitive.BLOCK_CIPHER, 0, 128),       # etype 23 -- quantum-vulnerable
}

_FALLBACK = (CryptoPrimitive.UNKNOWN, None, None)

# ---------------------------------------------------------------------------
# Sized classical key names (Phase 255 D-03 / A-15 / A-16)
# The CBOM builder registers a certificate key as f"{alg}-{size}" (e.g.
# "ECDSA-256", "RSA-8192"). Such a name resolves to its family row's primitive
# at NIST level 0, with the classical level from NIST SP 800-57 Part 1 Table 2.
# One alternation group, no nested quantifiers (T-255-01). The size is
# ASCII-only and at most six digits, and the name must match in full
# (fullmatch): names come from scanned hosts, and int() raises on Python 3.11+
# for more than 4300 digits (code review CR-01).
# ---------------------------------------------------------------------------
_SIZED_FAMILY_RE = re.compile(r"(rsa-pss|rsa|ecdsa|ec|ed25519|ed448|dsa)-([0-9]{1,6})")

# RSA and DSA: floor to the largest listed modulus at or below N (A-15);
# below 1024 the classical level is unknown (A-16).
_RSA_CLASSICAL: tuple[tuple[int, int], ...] = (
    (1024, 80),
    (2048, 112),
    (3072, 128),
    (4096, 152),
    (7680, 192),
    (15360, 256),
)

# ECDSA / EC: exact curve sizes only; an unlisted size is unknown (A-16).
_EC_CLASSICAL: dict[int, int] = {192: 96, 224: 112, 256: 128, 384: 192, 521: 256}


def _classify_sized(key: str) -> tuple[CryptoPrimitive, int | None, int | None] | None:
    """Resolve ``<family>-<size>`` to (family primitive, 0, classical level)."""
    match = _SIZED_FAMILY_RE.fullmatch(key)
    if match is None:
        return None
    family, size_text = match.group(1), match.group(2)
    size = int(size_text)
    primitive, _level, family_classical = _ALGORITHM_TABLE[family]
    if family in ("rsa", "rsa-pss", "dsa"):
        # Code review IN-01: SP 800-57 Part 1 Table 2 rates finite-field DSA
        # like RSA (L=1024 -> 80, 2048 -> 112, 3072 -> 128).
        classical: int | None = None
        for bits, strength in _RSA_CLASSICAL:
            if size >= bits:
                classical = strength
    elif family in ("ecdsa", "ec"):
        classical = _EC_CLASSICAL.get(size)
    else:
        # Ed25519 / Ed448: the size does not refine the family value.
        classical = family_classical
    return (primitive, 0, classical)


def resolve_algorithm_key(name: str) -> str | None:
    """Normalise ``name`` to the classifier key it resolves to, or ``None``.

    Shared by :func:`classify_algorithm` and the FIPS 140-3 approved-algorithm
    catalog under ``quirk.compliance``, so the FIPS table can never normalise
    differently from the classifier.

    Steps: (1) strip the ``@vendor`` suffix, (2) lowercase, (3) direct
    ``_ALGORITHM_TABLE`` hit, (4) letter/digit hyphen insertion then table hit
    (``"aes128ctr"`` -> ``"aes128-ctr"``), (5) a sized classical key name
    ``<family>-<size>`` (family one of rsa, rsa-pss, ecdsa, ec, ed25519, ed448, dsa)
    returns the lowercased step-2 key. Anything else, including an empty name,
    returns ``None``.
    """
    if not name:
        return None

    # Step 1: strip vendor suffix
    normalized = name.split("@")[0]

    # Step 2: lowercase
    key = normalized.lower()

    # Step 3: direct lookup
    if key in _ALGORITHM_TABLE:
        return key

    # Step 4: fuzzy normalization — handle SSH-style compact names like
    # "aes128ctr" that may arrive without hyphens
    # Insert hyphen between letters and digits when not already present:
    # "aes128ctr" -> not in table, but "aes128-ctr" might be
    denormalized = re.sub(r"([a-z])(\d)", r"\1-\2", key)
    denormalized = re.sub(r"(\d)([a-z])", r"\1-\2", denormalized)
    if denormalized != key and denormalized in _ALGORITHM_TABLE:
        return denormalized

    # Step 5: sized classical key names (Phase 255 D-03)
    if _SIZED_FAMILY_RE.fullmatch(key) is not None:
        return key

    return None


def sized_key_name(alg: str, size: int | None) -> str:
    """Name a key ``<alg>-<size>`` only when that resolves to a sized family.

    Shared by the CBOM builder's TLS certificate-key branch and the report's
    algorithm inventory, so both surfaces name a key the same way (Phase 263
    D-07). ``RSA`` at 2048 bits becomes ``RSA-2048``. A name that is not a sized
    family (``RS256``, ``RSASHA256``, ``ssh-rsa``, ``ML-DSA-65``) keeps its bare
    form; a size suffix would make it resolve to nothing and read ``unknown``
    (263 review iteration 2, CR-01). Callers pass ``size`` separately to
    ``fips_status`` for the bare form.
    """
    if not size:
        return alg
    candidate = f"{alg}-{size}"
    key = resolve_algorithm_key(candidate)
    if key is not None and _SIZED_FAMILY_RE.fullmatch(key) is not None:
        return candidate
    return alg


def classify_algorithm(
    name: str,
) -> tuple[CryptoPrimitive, int | None, int | None]:
    """Classify a cryptographic algorithm string.

    Normalisation is shared with the FIPS table through
    :func:`resolve_algorithm_key`:
    1. Strip vendor suffixes (``@openssh.com``, ``@libssh.org``, etc.)
    2. Lowercase the result
    3. Direct lookup in ``_ALGORITHM_TABLE``
    4. If not found, attempt a secondary lookup after removing hyphens between
       a letter and a digit (e.g. ``"aes128ctr"`` -> ``"aes128-ctr"``)
    5. If still not found, resolve a sized classical key name
       ``<family>-<size>`` (family one of rsa, rsa-pss, ecdsa, ec, ed25519, ed448,
       dsa) to the family primitive at NIST level 0 with an SP 800-57
       classical level (``"ECDSA-256"`` -> ``(SIGNATURE, 0, 128)``). Explicit
       table rows such as ``rsa-2048`` always win (steps 3-4 run first).

    Args:
        name: Raw algorithm string from TLS, SSH, or certificate scanner output.

    Returns:
        A 3-tuple ``(CryptoPrimitive, nist_quantum_level, classical_security_level)``.
        Unknown algorithms return ``(CryptoPrimitive.UNKNOWN, None, None)``.
    """
    resolved = resolve_algorithm_key(name)
    if resolved is None:
        return _FALLBACK
    result = _ALGORITHM_TABLE.get(resolved)
    if result is not None:
        return result
    sized = _classify_sized(resolved)
    if sized is not None:
        return sized
    return _FALLBACK
