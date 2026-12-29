"""CBOM builder — converts a list of CryptoEndpoint scan results into a
CycloneDX Bom object with deduplicated algorithm components, certificate
components, and protocol components.

Usage::

    from quirk.cbom.builder import build_cbom
    from quirk.models import CryptoEndpoint

    bom = build_cbom(endpoints)
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Optional

from cyclonedx.model import Property
from cyclonedx.model.bom import Bom, BomMetaData
from cyclonedx.model.bom_ref import BomRef
from cyclonedx.model.component import Component, ComponentType
from cyclonedx.model.dependency import Dependency
from cyclonedx.model.impact_analysis import ImpactAnalysisState
from cyclonedx.model.vulnerability import Vulnerability, VulnerabilityAnalysis
from cyclonedx.model.crypto import (
    AlgorithmProperties,
    CertificateProperties,
    CryptoAssetType,
    CryptoExecutionEnvironment,
    CryptoPrimitive,
    CryptoProperties,
    ProtocolProperties,
    ProtocolPropertiesCipherSuite,
    ProtocolPropertiesType,
)

from quirk import __version__ as PLATFORM_VERSION  # closes cbom-intel-reports/IN-01 (Phase 77 D-07)
from quirk.cbom.classifier import classify_algorithm, sized_key_name
from quirk.compliance.cmvp import coverage_for_algorithm, historical_for_algorithm  # Phase 81 CMVP-01 / 263 D-17
from quirk.models import CryptoEndpoint
from quirk.util.safe_exc import safe_str  # JSONDecodeError sanitization in _extract_ssh_algorithms
from quirk.util.weak_crypto import is_rsa_key_alg  # Phase 277 D-13

import logging

logger = logging.getLogger(__name__)


def _sanitize_hw_str(value: str, maxlen: int = 256) -> str:
    """Strip control characters and truncate scanner-derived hardware strings.

    CR-01 (Phase 129): safe_str() is designed for BaseException objects only.
    Use this purpose-built helper for plain hw_device dict values.
    """
    return re.sub(r"[\x00-\x1f\x7f]", "", value)[:maxlen]


def _safe_bom_ref_host(host: str) -> str:
    """Normalize host for use in bom_ref — replace colons/slashes to avoid
    IPv6 ambiguity and namespace-prefix collisions (CR-02, Phase 129)."""
    return host.replace(":", "_").replace("/", "_")


# ---------------------------------------------------------------------------
# Module-level skip lists — exposed so unit tests can drive parametrize off them.
# Per D-10 / D-11 (Phase 42).
# ---------------------------------------------------------------------------

MOTION_PLAINTEXT_PROTOCOLS: frozenset[str] = frozenset({
    "KAFKA-PLAIN", "AMQP-PLAIN", "REDIS-PLAIN",
})

DAR_SKIP_PROTOCOLS: frozenset[str] = frozenset({
    "POSTGRESQL", "MYSQL", "RDS",
    "S3", "AZURE_BLOB",
    "KUBERNETES", "VAULT",
    "GCP", "CLOUD_SQL",
})

HARDWARE_PROTOCOLS: frozenset[str] = frozenset({
    "HARDWARE",  # defensive sentinel — HWCOMPAT-05 (Phase 129)
})

# Phase 263 D-09/D-10: rows that carry no TLS and no cryptographic material.
# They previously fell through to the Pass-1/2/3 TLS default and became phantom
# crypto/protocol/tls/* components. Pass 1 registers nothing for them (HTTP only
# leaves PLAINTEXT_HTTP_COVERAGE_NOTE). NON_ASSET_PROTOCOLS in
# quirk/intelligence/evidence.py is deliberately NOT widened (it drives scan-error
# and assessable counts; no score may move).
NON_TLS_TRANSPORT_PROTOCOLS: frozenset[str] = frozenset({"HTTP", "UNKNOWN", "ERROR"})

# Literal only (T-88-03): never interpolate host or port into a coverage note.
PLAINTEXT_HTTP_COVERAGE_NOTE = (
    "plaintext endpoint \u2014 HTTP service uses no TLS; no cryptographic material observed"
)

# Phase 263 D-11: labels that intentionally take the Pass-3 TLS default. Documentation
# only, not used in build logic; tests/test_protocol_label_completeness.py enforces that
# every protocol label assigned in quirk/ and run_scan.py is classified.
TLS_FAMILY_PROTOCOLS: frozenset[str] = frozenset({
    "TLS",
    # Email (quirk/scanner/email_scanner.py EMAIL_PORTS)
    "SMTPS", "SMTP-STARTTLS", "IMAPS", "IMAP-STARTTLS", "POP3S", "POP3-STARTTLS",
    # Brokers over TLS (quirk/scanner/broker_scanner.py); the mixed-case Azure label
    # is the one the scanner actually assigns, the upper-case one is an evidence.py key.
    "KAFKA-TLS", "REDIS-TLS", "AMQPS", "AMQPS/Azure-ServiceBus", "AMQPS/AZURE-SERVICEBUS",
    "HTTPS/AWS-SQS",
})

# Pass 2 (certificate components) skip set.
CERT_PASS_SKIP_PROTOCOLS: frozenset[str] = frozenset({
    "SSH", "BEARER_TOKEN", "JWT", "CONTAINER", "SOURCE", "KERBEROS", "SAML", "DNSSEC", "SMIME", "ADCS",
    "CODE_SIGNING",
    "REST_FUZZ",  # Phase 96 FUZZ-01: no X.509 cert — active fuzz findings carry no TLS metadata
    "OPENAPI",    # Phase 94 SPEC-01: spec findings carry no X.509 cert — algorithm registered in Pass-1
    *DAR_SKIP_PROTOCOLS,
    *MOTION_PLAINTEXT_PROTOCOLS,
    *HARDWARE_PROTOCOLS,  # HWCOMPAT-05: defensive skip for hardware endpoints (Phase 129)
    *NON_TLS_TRANSPORT_PROTOCOLS,  # Phase 263 D-10
})

# Pass 3 (protocol components) skip set.
PROTOCOL_PASS_SKIP_PROTOCOLS: frozenset[str] = frozenset({
    "JWT", "BEARER_TOKEN", "CONTAINER", "SOURCE", "AWS", "AZURE",
    "DNSSEC", "SAML", "KERBEROS", "SMIME", "ADCS", "CODE_SIGNING",
    "REST_FUZZ",  # Phase 96 FUZZ-01: no ProtocolProperties; skipped to prevent phantom protocol:tls components
    "OPENAPI",    # Phase 94 SPEC-01: no ProtocolProperties; skipped to prevent phantom protocol:tls components
    *DAR_SKIP_PROTOCOLS,
    *MOTION_PLAINTEXT_PROTOCOLS,
    *HARDWARE_PROTOCOLS,  # HWCOMPAT-05: defensive skip for hardware endpoints (Phase 129)
    *NON_TLS_TRANSPORT_PROTOCOLS,  # Phase 263 D-10
})


# ---------------------------------------------------------------------------
# New-protocol helper functions
# ---------------------------------------------------------------------------

def _extract_algo_from_rule_id(rule_id: str | None) -> str | None:
    """Extract algorithm name hint from semgrep rule_id.

    E.g., 'python.cryptography.security.insecure-hash-algorithms-md5' -> 'MD5'
    """
    if not rule_id:
        return None
    # Tokenize on '.'/'-'/'_' and match whole tokens rather than unanchored
    # substrings (WR-02, Phase 130). Substring matching fired phantom hints when
    # an algorithm name was embedded in an unrelated word ("ve(rsa)", "mo(des)").
    # A size token ("2048", "256", ...) only yields a granular hint when it is
    # the token immediately following its algorithm token. This matcher returns a
    # single best-effort hint and is order-sensitive: it does NOT exhaustively
    # extract every algorithm named in a multi-algorithm rule.
    tokens = [t for t in re.split(r"[.\-_]+", rule_id.lower()) if t]
    token_set = set(tokens)

    def _size_after(algo: str, sizes: frozenset[str]) -> Optional[str]:
        """Return the size token if `algo` is immediately followed by one of `sizes`."""
        for i, tok in enumerate(tokens):
            if tok == algo and i + 1 < len(tokens) and tokens[i + 1] in sizes:
                return tokens[i + 1]
        return None

    # Priority order — most specific first. Distinct tokens mean "ecdsa" can no
    # longer be shadowed by "dsa" (or "3des" by "des"); the order now only fixes
    # which single hint a multi-algorithm rule resolves to.
    if "sha1" in token_set or _size_after("sha", frozenset({"1"})):
        return "SHA-1"
    if "ecdsa" in token_set:
        return "ECDSA"
    if "blowfish" in token_set:
        return "Blowfish"
    if "3des" in token_set:
        return "3DES"
    if "md5" in token_set:
        return "MD5"
    if "md4" in token_set:
        return "MD4"
    if "rc4" in token_set:
        return "RC4"
    # RSA: granular key-size variant before bare "rsa" fallback (AUDIT-05)
    rsa_size = _size_after("rsa", frozenset({"1024", "2048", "3072", "4096"}))
    if rsa_size:
        return f"RSA-{rsa_size}"
    if "rsa" in token_set:
        return "RSA"
    if "dsa" in token_set:
        return "DSA"
    if "des" in token_set:
        return "DES"
    # AES: granular key-size variant (incl. aes-192) before bare "aes" (AUDIT-05)
    aes_size = _size_after("aes", frozenset({"128", "192", "256"}))
    if aes_size:
        return f"AES-{aes_size}"
    if "aes" in token_set:
        return "AES"
    return None


def _normalize_cloud_key_spec(key_spec: str) -> str | None:
    """Normalize AWS KMS KeySpec, Azure key_type, or GCP algorithm string to algorithm name."""
    spec_upper = (key_spec or "").upper().replace("-", "_")
    mapping = {
        "RSA_2048": "RSA", "RSA_3072": "RSA", "RSA_4096": "RSA",
        "ECC_NIST_P256": "ECDSA", "ECC_NIST_P384": "ECDSA", "ECC_NIST_P521": "ECDSA",
        "ECC_SECG_P256K1": "ECDSA", "SYMMETRIC_DEFAULT": "AES-256-GCM",
        "RSA": "RSA", "RSA_HSM": "RSA", "EC": "ECDSA", "EC_HSM": "ECDSA",
        "OCT": "AES-256-GCM", "OCT_HSM": "AES-256-GCM",
        # GCP Cloud KMS algorithm strings (Phase 26)
        "RSA_SIGN_PKCS1_2048_SHA256": "RSA", "RSA_SIGN_PKCS1_3072_SHA256": "RSA",
        "RSA_SIGN_PKCS1_4096_SHA256": "RSA", "RSA_SIGN_PKCS1_4096_SHA512": "RSA",
        "RSA_SIGN_PSS_2048_SHA256": "RSA", "RSA_SIGN_PSS_3072_SHA256": "RSA",
        "RSA_SIGN_PSS_4096_SHA256": "RSA", "RSA_SIGN_PSS_4096_SHA512": "RSA",
        "RSA_SIGN_RAW_PKCS1_2048": "RSA", "RSA_SIGN_RAW_PKCS1_3072": "RSA",
        "RSA_SIGN_RAW_PKCS1_4096": "RSA",
        "RSA_DECRYPT_OAEP_2048_SHA256": "RSA", "RSA_DECRYPT_OAEP_3072_SHA256": "RSA",
        "RSA_DECRYPT_OAEP_4096_SHA256": "RSA", "RSA_DECRYPT_OAEP_4096_SHA512": "RSA",
        "RSA_DECRYPT_OAEP_2048_SHA1": "RSA", "RSA_DECRYPT_OAEP_3072_SHA1": "RSA",
        "RSA_DECRYPT_OAEP_4096_SHA1": "RSA",
        "EC_SIGN_P256_SHA256": "ECDSA", "EC_SIGN_P384_SHA384": "ECDSA",
        "EC_SIGN_SECP256K1_SHA256": "ECDSA", "EC_SIGN_ED25519": "EdDSA",
        "GOOGLE_SYMMETRIC_ENCRYPTION": "AES-256-GCM",
        "AES_128_GCM": "AES-128-GCM", "AES_256_GCM": "AES-256-GCM",
        "AES_128_CBC": "AES-128-CBC", "AES_256_CBC": "AES-256-CBC",
        "AES_128_CTR": "AES-128-CTR", "AES_256_CTR": "AES-256-CTR",
        "HMAC_SHA256": "HMAC", "HMAC_SHA1": "HMAC", "HMAC_SHA384": "HMAC",
        "HMAC_SHA512": "HMAC", "HMAC_SHA224": "HMAC",
        "EXTERNAL_SYMMETRIC_ENCRYPTION": "AES-256-GCM",
        "ML_KEM_768": "ml-kem-768", "ML_KEM_1024": "ml-kem-1024",
        "KEM_XWING": "ml-kem-768",
        "PQ_SIGN_ML_DSA_44": "ml-dsa-44", "PQ_SIGN_ML_DSA_65": "ml-dsa-65",
        "PQ_SIGN_ML_DSA_87": "ml-dsa-87",
        "PQ_SIGN_SLH_DSA_SHA2_128S": "slh-dsa-128",
        "PQ_SIGN_HASH_SLH_DSA_SHA2_128S_SHA256": "slh-dsa-128",
        "PQ_SIGN_ML_DSA_44_EXTERNAL_MU": "ml-dsa-44",
        "PQ_SIGN_ML_DSA_65_EXTERNAL_MU": "ml-dsa-65",
        "PQ_SIGN_ML_DSA_87_EXTERNAL_MU": "ml-dsa-87",
    }
    return mapping.get(spec_upper)

# Tool version — single-source via `from quirk import __version__ as PLATFORM_VERSION`
# at module top (Phase 77 D-07 / cbom-intel-reports/IN-01).

# ---------------------------------------------------------------------------
# Cipher suite decomposition
# ---------------------------------------------------------------------------

# Ordered fragment rules for TLS cipher suite decomposition.
# Each entry is (fragment_pattern, canonical_name) where fragment_pattern is
# matched against the uppercase suite name token list.
_KEX_MAP: dict[str, str] = {
    "ECDHE": "X25519",
    "ECDH": "X25519",
    "DHE": "DH-GroupExchange",
    "DH": "DH-2048",
    "RSA": "RSA-kex",  # D-08/WR-12 Phase 73: relabel to disambiguate from cert-signature RSA-auth
    # Phase 90 PQC-02 gap-closure: bare hybrid NamedGroup-4588 name observed by
    # the raw openssl s_client probe — no _WITH_ separator, single token, maps
    # directly to the existing classifier alias x25519mlkem768 → (KEM, 3, 192).
    "X25519MLKEM768": "X25519MLKEM768",
}

_ENC_MAP: dict[str, str] = {
    "AES_256_GCM": "AES-256-GCM",
    "AES_128_GCM": "AES-128-GCM",
    "AES_256_CCM_8": "AES-256-CCM-8",
    "AES_128_CCM_8": "AES-128-CCM-8",
    "AES_256_CCM": "AES-256-CCM",
    "AES_128_CCM": "AES-128-CCM",
    "AES_256_CBC": "AES-256-CBC",
    "AES_128_CBC": "AES-128-CBC",
    "CHACHA20_POLY1305": "ChaCha20-Poly1305",
    "3DES_EDE_CBC": "3DES",
    "RC4_128": "RC4",
    "RC4": "RC4",
}

_AUTH_MAP: dict[str, str] = {
    "RSA": "RSA",
    "ECDSA": "ECDSA",
    "DSS": "DSA",
    "PSK": "PSK",
    "ANON": None,  # anonymous — no auth
}

_MAC_MAP: dict[str, str] = {
    "SHA384": "SHA-384",
    "SHA256": "SHA-256",
    "SHA": "SHA-1",
    "MD5": "MD5",
    "GCM": None,   # integrated in AEAD — not a separate MAC
    "CCM": None,
    "POLY1305": None,  # integrated in ChaCha20-Poly1305
}


def _decompose_cipher_suite(suite: str) -> list[str]:
    """Decompose a TLS cipher suite name into constituent algorithm names.

    Examples:
        TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384 -> ['X25519', 'RSA', 'AES-256-GCM', 'SHA-384']
        TLS_AES_256_GCM_SHA384 (TLSv1.3) -> ['AES-256-GCM', 'SHA-384']
        TLS_RSA_WITH_AES_128_CBC_SHA -> ['RSA', 'AES-128-CBC', 'SHA-1']
    """
    if not suite:
        return []

    upper = suite.upper()

    # Detect TLSv1.3 suites — no key exchange in the suite name
    # TLSv1.3 suites look like TLS_AES_* or TLS_CHACHA20_*
    is_tls13 = bool(re.match(r"^TLS_(AES|CHACHA20|CAMELLIA)", upper))

    parts: list[str] = []

    # ---- Before WITH: key-exchange and authentication ----
    # Split on "WITH" to separate key-exchange from cipher
    if "_WITH_" in upper:
        pre_with, post_with = upper.split("_WITH_", 1)
    elif is_tls13:
        pre_with = ""
        post_with = upper[4:]  # strip leading "TLS_"
    else:
        pre_with = upper
        post_with = ""

    # Parse pre-WITH tokens for KEX and AUTH
    pre_tokens = pre_with.replace("TLS_", "").split("_")

    if not is_tls13:
        # Key exchange — first match wins
        kex_name: str | None = None
        for i, token in enumerate(pre_tokens):
            if token in _KEX_MAP:
                kex_name = _KEX_MAP[token]
                break
        if kex_name:
            parts.append(kex_name)

        # Authentication — may be separate from KEX in pre_tokens
        # e.g. ECDHE_RSA -> KEX=X25519, AUTH=RSA
        # Find auth token that is different from the KEX token
        kex_token_used = None
        for token in pre_tokens:
            if token in _KEX_MAP:
                kex_token_used = token
                break

        for token in pre_tokens:
            if token == kex_token_used:
                continue
            if token in _AUTH_MAP:
                auth_name = _AUTH_MAP[token]
                if auth_name and auth_name not in parts:
                    parts.append(auth_name)
                break

    # ---- Post-WITH: encryption + MAC ----
    # Build a "joined" string for multi-token matching (e.g. AES_256_GCM)
    remaining = post_with

    enc_found: str | None = None
    for key, name in _ENC_MAP.items():
        if key in remaining:
            enc_found = name
            break

    if enc_found:
        parts.append(enc_found)

    # Extract trailing MAC token
    # MAC is the last token in the suite name (after enc cipher)
    post_tokens = remaining.split("_")
    last = post_tokens[-1] if post_tokens else ""
    second_last = post_tokens[-2] if len(post_tokens) >= 2 else ""

    # Try two-token combo first (e.g. SHA_384 -> SHA384)
    combo = f"{second_last}{last}"
    mac_name = _MAC_MAP.get(combo) or _MAC_MAP.get(last)
    if mac_name:
        parts.append(mac_name)

    return [p for p in parts if p]  # filter None already done above


# ---------------------------------------------------------------------------
# Component factory helpers
# ---------------------------------------------------------------------------

def _normalize_bom_ref_key(name: str) -> str:
    """Convert a name to a safe bom_ref fragment."""
    return re.sub(r"[^a-zA-Z0-9._-]", "_", name).lower()


def _make_algorithm_component(
    name: str,
    bom_ref_key: str,
    key_size: int | None = None,
) -> Component:
    """Build a CRYPTOGRAPHIC_ASSET/ALGORITHM Component."""
    primitive, nist_level, classical_level = classify_algorithm(name)

    algo_props = AlgorithmProperties(
        primitive=primitive,
        nist_quantum_security_level=nist_level,
        classical_security_level=classical_level,
        execution_environment=CryptoExecutionEnvironment.SOFTWARE_PLAIN_RAM,
        parameter_set_identifier=str(key_size) if key_size is not None else None,
    )
    # quirk:fips140-3-status comes from the sourced FIPS 140-3 approved-algorithm
    # table (Phase 263 D-07), never from the NIST quantum level and never from
    # CMVP name matching. v4.10-D-01 still forbids the "certified" tier. Phase 81
    # CMVP-01 / D-81-R3: quirk:cmvp-coverage is an *additional* informational
    # property alongside it. Note: when a bare name is registered several times,
    # _register_algorithm keeps the worst-case status and its key_size (CR-02).
    # Imported here, not at module top: fips_approved imports quirk.cbom.classifier,
    # whose package __init__ imports this module, so a top-level import makes
    # `import quirk.compliance.fips_approved` fail in a fresh interpreter.
    from quirk.compliance.fips_approved import fips_status

    properties = [Property(name="quirk:fips140-3-status", value=fips_status(name, key_size))]
    _cmvp_coverage = coverage_for_algorithm(name)
    if _cmvp_coverage:
        _module_names = ", ".join(m["name"] for m in _cmvp_coverage)
        properties.append(Property(name="quirk:cmvp-coverage", value=_module_names))
    # Phase 263 D-17: quirk:cmvp-coverage is Active-only. Historical certificates
    # are listed separately and are never current coverage. Revoked never appears.
    _cmvp_historical = historical_for_algorithm(name)
    if _cmvp_historical:
        _hist_names = ", ".join(m["name"] for m in _cmvp_historical)
        properties.append(Property(name="quirk:cmvp-historical", value=_hist_names))
    return Component(
        name=name,
        type=ComponentType.CRYPTOGRAPHIC_ASSET,
        bom_ref=f"crypto/algorithm/{bom_ref_key}",
        crypto_properties=CryptoProperties(
            asset_type=CryptoAssetType.ALGORITHM,
            algorithm_properties=algo_props,
        ),
        properties=properties,
    )


def _extract_ssh_algorithms(ssh_audit_json_str: str | None) -> dict[str, list[dict]]:
    """Parse ssh_audit_json and return kex/key/enc/mac algorithm lists.

    Returns empty dict on None or invalid JSON.
    """
    if not ssh_audit_json_str:
        return {}
    try:
        data = json.loads(ssh_audit_json_str)
    except json.JSONDecodeError as e:
        # closes cbom-intel-reports/IN-02 (Phase 77 D-08) — no longer silent;
        # surface parse failure via Phase 59 safe_str sanitization.
        logger.warning("Failed to parse SSH algorithms JSON: %s", safe_str(e))
        return {}
    except (TypeError, ValueError):
        return {}
    result: dict[str, list[dict]] = {}
    for section in ("kex", "key", "enc", "mac"):
        items = data.get(section, [])
        if isinstance(items, list):
            result[section] = items
    return result


# ---------------------------------------------------------------------------
# Registry helper
# ---------------------------------------------------------------------------

def _register_algorithm(
    name: str,
    registry: dict[str, Component],
    key_size: int | None = None,
) -> str:
    """Ensure an algorithm component exists in registry; return its bom_ref key.

    A bare name (``RSA``) registered again with a key_size whose FIPS verdict is
    worse than the existing component's is rebuilt at that key_size (Phase 263
    review CR-02). On an equal verdict the smaller key_size wins (review
    iteration 2 WR-02). The component therefore carries the worst-case status
    and the weakest key's parameterSetIdentifier, whatever the endpoint order.
    """
    bom_ref_key = _normalize_bom_ref_key(name)
    if bom_ref_key not in registry:
        registry[bom_ref_key] = _make_algorithm_component(name, bom_ref_key, key_size)
    elif key_size is not None:
        from quirk.compliance.fips_approved import FIPS_STATUS_RANK, fips_status

        existing = registry[bom_ref_key]
        current = next(
            (p.value for p in existing.properties if p.name == "quirk:fips140-3-status"),
            None,
        )
        candidate = fips_status(existing.name, key_size)
        cur_rank = FIPS_STATUS_RANK.get(current, 0)
        cand_rank = FIPS_STATUS_RANK.get(candidate, 0)
        cur_size = existing.crypto_properties.algorithm_properties.parameter_set_identifier
        if cand_rank > cur_rank or (
            cand_rank == cur_rank and _is_smaller_key(key_size, cur_size)
        ):
            registry[bom_ref_key] = _make_algorithm_component(
                existing.name, bom_ref_key, key_size
            )
    return bom_ref_key


def _is_smaller_key(candidate, current) -> bool:
    """True when ``candidate`` names a smaller key than ``current`` (WR-02).

    ``current`` is a parameterSetIdentifier string or None; None loses to any
    size. A value that is not a whole number never replaces, so a malformed size
    from a connector cannot raise here.
    """
    try:
        cand = int(candidate)
    except (TypeError, ValueError):
        return False
    if current is None:
        return True
    try:
        return cand < int(current)
    except (TypeError, ValueError):
        return False


def _extract_fp(service_detail: str | None) -> str | None:
    """Extract the SHA-256 fingerprint hex from a CODE_SIGNING service_detail token.

    service_detail is pipe-delimited; this returns the value of the first
    "fingerprint=<hex>" token.  Returns None when the token is absent.

    Example: "fingerprint=deadbeef...|weak" → "deadbeef..."

    Security note (T-95-05): only the fixed "fingerprint=" token is parsed;
    no eval or exec is performed; unrecognised tokens are silently ignored.
    """
    if not service_detail:
        return None
    for token in service_detail.split("|"):
        if token.startswith("fingerprint="):
            value = token[len("fingerprint="):]
            return value if value else None
    return None


def _surrogate_alg(alg: str) -> str:
    """The key-algorithm part of a surrogate key, by family (Phase 277 D-13).

    The code-signing file parser always says ``RSA`` (D-28) while the TLS scanner
    says ``RSA-PSS`` for an id-RSASSA-PSS key. The same certificate seen through
    both would otherwise be two CBOM components, so the two RSA names compare as
    one. Every other name is unchanged.
    """
    return "RSA" if is_rsa_key_alg(alg) else alg


def _codesign_surrogate_key(ep: "CryptoEndpoint") -> tuple[str, str, str, str] | None:
    """Compute the cross-source surrogate key for a CODE_SIGNING endpoint.

    Returns (sensor_id, cert_subject, cert_pubkey_alg, cert_not_after) when all
    three cert fields are non-empty, else None.  The surrogate key is used to
    detect certs already emitted via TLS Pass-2 (CSIGN-03 cross-source dedup).

    sensor_id is the first element so the index is sensor-scoped and two sensors
    presenting the same wildcard cert do not collapse into each other (CR-02).
    NULL/missing sensor_id maps to "" (backward-compatible single-sensor path).
    """
    sid = str(getattr(ep, "sensor_id", None) or "")
    subj = str(getattr(ep, "cert_subject", "") or "").strip()
    alg = str(getattr(ep, "cert_pubkey_alg", "") or "").strip()
    not_after = str(getattr(ep, "cert_not_after", "") or "").strip()
    if subj and alg and not_after:
        return (sid, subj, _surrogate_alg(alg), not_after)
    return None


def _tls_surrogate_key(ep: "CryptoEndpoint") -> tuple[str, str, str, str] | None:
    """Compute the surrogate key for a TLS endpoint's certificate.

    Returns (sensor_id, cert_subject, cert_pubkey_alg, cert_not_after) when all
    three cert fields are non-empty, else None.

    sensor_id is the first element so the index is sensor-scoped and two sensors
    presenting the same wildcard cert do not overwrite each other's index entry
    (CR-02).  NULL/missing sensor_id maps to "" (backward-compatible).
    """
    sid = str(getattr(ep, "sensor_id", None) or "")
    subj = str(getattr(ep, "cert_subject", "") or "").strip()
    alg = str(getattr(ep, "cert_pubkey_alg", "") or "").strip()
    not_after = str(getattr(ep, "cert_not_after", "") or "").strip()
    if subj and alg and not_after:
        return (sid, subj, _surrogate_alg(alg), not_after)
    return None


def _emit_coverage_note(bom_component: Component | None, note: str) -> None:
    """Attach a quirk:coverage-note property to the Bom root component (D-06).

    Used for genuinely plaintext endpoints or library-level-only observations
    where no cryptographic algorithm can be catalogued. Note values MUST be
    hardcoded string literals — never scanner-derived input (T-88-03).
    """
    if bom_component is None:
        return
    prop = Property(name="quirk:coverage-note", value=note)
    existing = list(bom_component.properties or [])
    existing.append(prop)
    bom_component.properties = existing


def _sensor_prefix(ep) -> str:
    """Return 'sensor_id:' prefix for bom_ref when ep has a non-null sensor_id.

    NULL sensor_id (implicit local sensor, backward-compat path) returns ''.
    Threaded through 4 host:port-keyed bom_ref derivation sites (MERGE-03):
      cert bom_ref (Pass 2), TLS surrogate index lookup (Pass 2b),
      SSH proto bom_ref (Pass 3), TLS proto bom_ref (Pass 3).
    NOT applied to the CODE_SIGNING codesign/ fallback — no cross-segment
    code-sign scenario in v5.4 scope.
    """
    sid = getattr(ep, "sensor_id", None)
    return f"{sid}:" if sid else ""


# ---------------------------------------------------------------------------
# Pass 5 — VEX emission from remediation items (Phase 181 SURF-01)
# ---------------------------------------------------------------------------
# T-181-01: a `not_observed` remediation item means "we did not verify" — it
# must map to ImpactAnalysisState.IN_TRIAGE and never to the state that
# asserts safety was established. That other state was never established
# here, so routing to it would publish an unverified safety claim inside a
# machine-readable artifact a client may feed straight into their own
# vulnerability-management tooling, with no human reading QUIRK's caveats in
# between. This map, and _make_vex_entry below, are the only places closure
# state crosses that boundary — keep every route through here honest.
_VEX_STATE_MAP: dict[str, ImpactAnalysisState] = {
    "closed": ImpactAnalysisState.RESOLVED,
    "open": ImpactAnalysisState.EXPLOITABLE,
    "resurfaced": ImpactAnalysisState.EXPLOITABLE,
    "not_observed": ImpactAnalysisState.IN_TRIAGE,
}


def _is_non_inventory_row(ep) -> bool:
    """True when a scan row is not an asset and must register no CBOM component.

    Phase 255 CBOM-05 (D-26): reuses the Phase 228/229 decision in
    quirk.intelligence.evidence rather than copying it. A PQC ADVISORY row, a CLOSED
    row, and a mail-port probe the service never answered (CONNECTION_REFUSED /
    TIMEOUT with no negotiated TLS version) would otherwise fall through to the
    default TLS branches and emit phantom algorithm, certificate and
    ``crypto/protocol/tls/...`` components.

    Phase 265 review WR-05: a ``STARTTLS_NOT_OFFERED`` row is a positive
    observation that TLS is not offered on that mail port (the report raises a
    HIGH for it), so it registers no component either, like the plaintext broker
    rows; otherwise Pass 3 declared a TLS protocol asset the scanner says is absent.
    """
    # A-04: imported here, not at module level. evidence.py imports
    # quirk.engine.findings_evaluator at module level, and the evaluator imports this
    # builder (function-locally since 255-06); a module-level import here would let
    # the CBOM module pull the evaluator in at import time and reopen that cycle.
    from quirk.engine.findings_evaluator import is_starttls_not_offered_row
    from quirk.intelligence.evidence import NON_ASSET_PROTOCOLS, is_unanswered_email_probe

    if str(getattr(ep, "protocol", "") or "").upper() in NON_ASSET_PROTOCOLS:
        return True
    return is_unanswered_email_probe(ep) or is_starttls_not_offered_row(ep)


def _make_vex_entry(item: dict) -> Optional[Vulnerability]:
    """Build one VEX Vulnerability entry from a remediation item dict, or
    return None when the item's state is not in _VEX_STATE_MAP (unmapped or
    unknown states emit nothing — an entry there would imply an assessment we
    explicitly declined to perform).

    The CycloneDX 1.6 JSON schema's definitions.vulnerability carries no
    "required" key (verified against the schema itself, not merely the
    Python constructor), so this minimal, honest entry is fully legal — no
    CVE-shaped id, no source, no ratings are invented to satisfy it.
    """
    state = _VEX_STATE_MAP.get(item.get("state"))
    if state is None:
        return None

    analysis = VulnerabilityAnalysis(
        state=state,
        detail=item.get("detail"),
        first_issued=item.get("first_seen"),
        last_updated=item.get("last_updated"),
    )
    return Vulnerability(
        id=item["slug"],
        description=item.get("title"),
        analysis=analysis,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_cbom(
    endpoints: list[CryptoEndpoint],
    hw_devices: list[dict] | None = None,
    remediation_items: list[dict] | None = None,
) -> Bom:
    """Convert a list of CryptoEndpoint scan results into a CycloneDX Bom.

    Processing order:
    1. Pass 1 — collect deduplicated algorithm components (keyed by bom_ref)
    2. Pass 2 — build certificate components (one per TLS endpoint with cert info)
    3. Pass 3 — build protocol components (one per endpoint)
    4. Pass 4 (NEW, Phase 129): Hardware FIRMWARE components from hw_devices.
    5. Pass 5 (NEW, Phase 181 SURF-01): VEX entries from remediation items.
    6. Assemble Bom with metadata

    Passes 1-3 skip every row ``_is_non_inventory_row`` rejects (Phase 255 CBOM-05:
    ADVISORY / CLOSED rows and unanswered email probes are not assets); Pass 2b is
    allow-listed to TLS / CODE_SIGNING rows, so those rows never reach it.

    Args:
        endpoints: List of CryptoEndpoint ORM objects from a scan run.
        hw_devices: list of annotated hw_device dicts (from _detect_crypto_bridges()).
                    None or [] skips Pass 4 entirely (backward-compatible).
        remediation_items: list of remediation item dicts (slug, title, state,
                    first_seen, last_updated, detail) for the CURRENT scan
                    only. None or [] skips Pass 5 entirely (backward-compatible)
                    — a zero-item scan produces output identical to before
                    this parameter existed.

    Returns:
        A CycloneDX Bom instance with CRYPTOGRAPHIC_ASSET components.
    """
    # keyed by bom_ref fragment (e.g. "aes-256-gcm")
    algo_registry: dict[str, Component] = {}
    cert_components: list[Component] = []
    protocol_components: list[Component] = []
    hw_components: list[Component] = []
    # D-06: accumulate affirmative no-crypto markers during Pass-1; attach after assembly
    coverage_notes: list[str] = []

    # ------------------------------------------------------------------ #
    # Pass 1 — Algorithm components                                        #
    # ------------------------------------------------------------------ #
    for ep in endpoints:
        if _is_non_inventory_row(ep):
            continue  # Phase 255 CBOM-05 D-26: not an asset
        if ep.protocol == "SSH":
            # SSH: parse ssh_audit_json
            ssh_data = _extract_ssh_algorithms(ep.ssh_audit_json)
            for section in ("kex", "key", "enc", "mac"):
                for entry in ssh_data.get(section, []):
                    alg = entry.get("algorithm")
                    if alg:
                        keysize = entry.get("keysize")
                        _register_algorithm(alg, algo_registry, key_size=keysize)
            # D-07: fallback — only register cert_pubkey_alg when ssh_audit_json was empty/unparseable;
            # if ssh_data is populated the host key algorithm is already captured from the key section.
            if ep.cert_pubkey_alg and not ssh_data:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "JWT":
            # JWT: cert_pubkey_alg holds algorithm (RS256, ES256, etc.)
            if ep.cert_pubkey_alg:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "BEARER_TOKEN":
            # TOKEN-02 (Phase 94): operator-supplied bearer credential, classified passively.
            # cert_pubkey_alg holds the declared JWT algorithm (e.g. RS256, ES256, HS256).
            # Label: "declared_algorithm (unverified)" — NEVER treated as enforced.
            # T-94-03: only the declared algorithm is registered; raw token never reaches CBOM.
            if ep.cert_pubkey_alg:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)
            # Affirmative coverage note — hardcoded literal per T-88-03 (never scanner-derived value)
            coverage_notes.append("bearer-token-declared-algorithm")

        elif ep.protocol == "CONTAINER":
            # Container: cipher_suite=library_name (e.g., "openssl", "libssl")
            # D-06 / SCORE-CBOM-01: library names are not algorithm names; emit coverage note
            # instead of registering a library string that would produce UNKNOWN primitive.
            if ep.cipher_suite:
                # D-06 / T-88-03: affirmative coverage marker (hardcoded literal — not scanner-derived value)
                coverage_notes.append(
                    "crypto library/pattern observed; algorithm-level detail not captured"
                    " by container scanner"
                )

        elif ep.protocol == "SOURCE":
            # Source: cipher_suite=semgrep rule_id, extract algorithm hint
            algo_hint = _extract_algo_from_rule_id(ep.cipher_suite)
            if algo_hint:
                _register_algorithm(algo_hint, algo_registry)
            elif ep.cipher_suite:
                # D-06 / T-88-03: raw rule ID does not encode a specific algorithm;
                # emit affirmative coverage note (hardcoded literal — never scanner-derived value)
                coverage_notes.append(
                    "crypto library/pattern observed; algorithm-level detail not captured"
                    " by source scanner"
                )

        elif ep.protocol in ("AWS", "AZURE", "GCP"):
            # Cloud: parse cloud_scan_json for algorithm/key spec
            try:
                cloud_data = json.loads(ep.cloud_scan_json or "{}")
            except (json.JSONDecodeError, TypeError, ValueError):
                cloud_data = {}
            key_spec = (cloud_data.get("KeySpec") or cloud_data.get("KeyAlgorithm")
                        or cloud_data.get("key_type") or cloud_data.get("gcp_algorithm"))
            if key_spec:
                normalized = _normalize_cloud_key_spec(key_spec)
                if normalized:
                    key_size = cloud_data.get("key_size") or ep.cert_pubkey_size
                    _register_algorithm(normalized, algo_registry, key_size=key_size)
            # Also register cert_pubkey_alg if set (ACM certs, GCS-SUMMARY sentinel is skipped via falsy check)
            if ep.cert_pubkey_alg and ep.cert_pubkey_alg not in ("GCS-SUMMARY",):
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "CLOUD_SQL":
            # Cloud SQL findings encode severity (HIGH/MEDIUM), not algorithm names.
            # Skip algorithm registration — finding detail is in cloud_scan_json.
            pass

        elif ep.protocol == "DNSSEC":
            # DNSSEC: cert_pubkey_alg holds the DNSKEY algorithm name
            # Exclude synthetic finding types — they are not real cryptographic algorithms
            if ep.cert_pubkey_alg and ep.cert_pubkey_alg not in ("NONE", "NSEC", "DS-MISMATCH", "SHA1-DS"):
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "SAML":
            # SAML: cert_pubkey_alg holds algorithm name (RSA, ECDSA) or SHA1 for URI findings
            if ep.cert_pubkey_alg:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "SMIME":
            # SMIME: cert_pubkey_alg holds algorithm name (RSA, ECDSA) from
            # userCertificate / userSMIMECertificate. Pass-1 only — Pass-2/3
            # skip the SMIME protocol literal (see skip tuples below).
            # Phase 79 SMIME-06.
            if ep.cert_pubkey_alg:
                _register_algorithm(
                    ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size
                )

        elif ep.protocol == "ADCS":
            # ADCS: cert_pubkey_alg holds the CA signing algorithm or template
            # key algorithm. Pass-1 only — Pass-2/3 skip the ADCS literal
            # (see skip tuples below). Phase 80 ADCS-06.
            if ep.cert_pubkey_alg:
                _register_algorithm(
                    ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size
                )

        elif ep.protocol == "CODE_SIGNING":
            # CODE_SIGNING: cert_pubkey_alg holds the signing key algorithm (RSA, ECDSA).
            # Pass-1 only — Pass-2/3 skip this protocol (cert dedup handled separately
            # after Pass-2; no ProtocolProperties for a non-transport protocol).
            # Phase 95 CSIGN-03.
            if ep.cert_pubkey_alg:
                _register_algorithm(
                    ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size
                )

        elif ep.protocol == "KERBEROS":
            # Kerberos: cert_pubkey_alg holds the etype name (e.g. "rc4-hmac", "aes256-cts-hmac-sha1-96")
            # Exclude "kerberos-unreachable" synthetic finding -- not a real algorithm (per D-18)
            if ep.cert_pubkey_alg and ep.cert_pubkey_alg != "kerberos-unreachable":
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "VAULT":
            # D-01: Vault transit key type lives in cert_pubkey_alg
            # (e.g., "rsa-2048", "aes256-gcm96", "ed25519")
            # VAULT stays in DAR_SKIP_PROTOCOLS for Pass-2/3 (no X.509 cert components)
            if ep.cert_pubkey_alg:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)

        elif ep.protocol == "MYSQL":
            # D-04: MySQL cipher in service_detail as "MySQL/<cipher>-ok" or "MySQL/<cipher>-weak"
            detail = ep.service_detail or ""
            if "/" in detail:
                cipher_part = detail.split("/", 1)[1]
                if cipher_part.endswith(("-ok", "-weak")):
                    cipher_name = cipher_part.rsplit("-", 1)[0]
                else:
                    cipher_name = cipher_part
                if cipher_name and cipher_name.upper() not in ("SSL-OFF", "UNSPECIFIED", ""):
                    _register_algorithm(cipher_name, algo_registry)
                elif cipher_name.upper() == "SSL-OFF":
                    # D-06 / T-88-03: affirmative no-crypto marker (hardcoded literal)
                    coverage_notes.append(
                        "plaintext endpoint — MySQL connection uses no TLS;"
                        " no cryptographic material observed"
                    )

        elif ep.protocol in ("POSTGRESQL", "RDS"):
            # D-04: Postgres/RDS: cert_pubkey_alg may be set by RDS connector; bare Postgres skips cleanly
            if ep.cert_pubkey_alg:
                _register_algorithm(ep.cert_pubkey_alg, algo_registry, key_size=ep.cert_pubkey_size)
            else:
                # D-06 / T-88-03: ssl-off endpoint — affirmative no-crypto marker (hardcoded literal)
                coverage_notes.append(
                    "plaintext endpoint — PostgreSQL/RDS connection uses no TLS;"
                    " no cryptographic material observed"
                )

        elif ep.protocol == "S3":
            # D-05: S3: service_detail encodes encryption posture
            # ("S3/sse-s3", "S3/sse-kms-aws", "S3/sse-kms-cmk", "S3/unencrypted")
            # Only register AES-256 when posture is positively confirmed as encrypted;
            # None/"" means "unknown" — do not emit a false-positive algorithm entry.
            _S3_ENCRYPTED_POSTURES = frozenset({
                "sse-s3", "sse-kms-aws", "sse-kms-cmk",
            })
            detail = ep.service_detail or ""
            detail_lower = detail.lower()
            if any(posture in detail_lower for posture in _S3_ENCRYPTED_POSTURES):
                _register_algorithm("AES-256", algo_registry)
            elif "unencrypted" in detail_lower or (detail and not any(
                posture in detail_lower for posture in _S3_ENCRYPTED_POSTURES
            )):
                # D-06 / T-88-03: unencrypted bucket — affirmative no-crypto marker (hardcoded literal)
                coverage_notes.append(
                    "unencrypted S3 endpoint — no server-side encryption observed;"
                    " no algorithm material to catalog"
                )

        elif ep.protocol == "AZURE_BLOB":
            # CONN-02: exact match on the connector's real strings
            # (azure_connector.py): BLOB/cmk, BLOB/platform-managed, BLOB/unknown.
            # Blob is always encrypted at rest by Azure; "unknown" means the key
            # source could not be read, so it is never reported as unencrypted.
            if ep.service_detail in ("BLOB/cmk", "BLOB/platform-managed"):
                _register_algorithm("AES-256", algo_registry)
            else:
                coverage_notes.append(
                    "Azure Blob endpoint — encryption key source unknown;"
                    " no algorithm material to catalog"
                )

        elif ep.protocol == "KUBERNETES":
            # Kubernetes config findings — no key material to catalog.
            pass

        elif ep.protocol in MOTION_PLAINTEXT_PROTOCOLS:
            # D-08: Plaintext broker subfamilies: no encryption to catalog (the absence IS the finding)
            pass

        elif ep.protocol in NON_TLS_TRANSPORT_PROTOCOLS:
            # Phase 263 D-09/D-10: no TLS, no crypto material; register nothing.
            if (
                ep.protocol == "HTTP"
                and PLAINTEXT_HTTP_COVERAGE_NOTE not in coverage_notes
            ):
                coverage_notes.append(PLAINTEXT_HTTP_COVERAGE_NOTE)

        else:
            # TLS (default for backwards compatibility with existing protocol values)
            if ep.cipher_suite and ep.cipher_suite.upper() not in ("SSH", ""):
                for algo_name in _decompose_cipher_suite(ep.cipher_suite):
                    _register_algorithm(algo_name, algo_registry)

            # Certificate public key algorithm
            if ep.cert_pubkey_alg:
                # 263 review iteration 2 CR-01: one shared naming rule with the
                # report inventory; only a sized family takes the -<size> suffix.
                pubkey_name = sized_key_name(ep.cert_pubkey_alg, ep.cert_pubkey_size)
                _register_algorithm(pubkey_name, algo_registry, key_size=ep.cert_pubkey_size)

            # Certificate signature algorithm
            if ep.cert_sig_alg:
                _register_algorithm(ep.cert_sig_alg, algo_registry)

    # ------------------------------------------------------------------ #
    # Pass 2 — Certificate components                                      #
    # ------------------------------------------------------------------ #
    for ep in endpoints:
        if _is_non_inventory_row(ep):
            continue  # Phase 255 CBOM-05 D-26: not an asset
        if ep.protocol in CERT_PASS_SKIP_PROTOCOLS:
            # BEARER_TOKEN (Phase 94 TOKEN-02) and JWT have no X.509 cert components —
            # their algorithm was already registered in Pass 1.
            # CODE_SIGNING (Phase 95 CSIGN-03): cert components emitted in the fingerprint
            # dedup pass below, not here, to enable TLS-wins cross-source reconciliation.
            # REST_FUZZ (Phase 96 FUZZ-01): active fuzz findings carry no TLS metadata;
            # skipped here to prevent phantom crypto/protocol/tls/* components.
            continue
        if not ep.cert_pubkey_alg:
            continue  # no cert info available

        cert_bom_ref = f"crypto/certificate/{_sensor_prefix(ep)}{ep.host}:{ep.port}"

        # Determine bom_ref keys for sig alg and pubkey alg
        sig_alg_ref: BomRef | None = None
        if ep.cert_sig_alg:
            sig_key = _normalize_bom_ref_key(ep.cert_sig_alg)
            sig_alg_ref = BomRef(value=f"crypto/algorithm/{sig_key}")

        pubkey_name = ep.cert_pubkey_alg
        if ep.cert_pubkey_size:
            pubkey_name = f"{ep.cert_pubkey_alg}-{ep.cert_pubkey_size}"
        pubkey_key = _normalize_bom_ref_key(pubkey_name)
        subject_pubkey_ref = BomRef(value=f"crypto/algorithm/{pubkey_key}")

        cert_props = CertificateProperties(
            subject_name=ep.cert_subject,
            issuer_name=ep.cert_issuer,
            not_valid_before=ep.cert_not_before,
            not_valid_after=ep.cert_not_after,
            signature_algorithm_ref=sig_alg_ref,
            subject_public_key_ref=subject_pubkey_ref,
            certificate_format="X.509",
        )
        cert_component = Component(
            name=f"cert:{ep.host}:{ep.port}",
            type=ComponentType.CRYPTOGRAPHIC_ASSET,
            bom_ref=cert_bom_ref,
            crypto_properties=CryptoProperties(
                asset_type=CryptoAssetType.CERTIFICATE,
                certificate_properties=cert_props,
            ),
        )
        cert_components.append(cert_component)

    # ------------------------------------------------------------------ #
    # Pass 2b — CODE_SIGNING certificate dedup (CSIGN-03, Phase 95)       #
    # ------------------------------------------------------------------ #
    # Build a surrogate-key index from TLS-derived cert components already
    # emitted in Pass 2.  Key = (cert_subject, cert_pubkey_alg, cert_not_after).
    # For each CODE_SIGNING endpoint:
    #   (a) Fingerprint-based same-source dedup: first occurrence for a given
    #       SHA-256 fingerprint wins; duplicates are skipped.
    #   (b) Cross-source surrogate dedup: when the surrogate key matches an
    #       existing TLS-derived cert component the TLS component wins and the
    #       CODE_SIGNING endpoint annotates it with a CycloneDX Property
    #       ("quirk:code-signing-eku" = "true") rather than emitting a new
    #       cert component.
    # Build a surrogate-key → cert-component index from the TLS-derived certs
    # emitted in Pass 2. Only TLS endpoints carry the (subject, alg, not_after)
    # metadata used by this dedup; restrict to them with an explicit allow-list
    # (an exclusion list would silently break if a new cert-emitting protocol
    # were added — WR-02).
    _TLS_CERT_SOURCE_PROTOCOLS = ("TLS",)
    _tls_surrogate_index: dict[tuple[str, str, str, str], Component] = {}
    for ep in endpoints:
        if ep.protocol not in _TLS_CERT_SOURCE_PROTOCOLS:
            continue
        key = _tls_surrogate_key(ep)
        if key is None:
            continue
        # Map to the cert component emitted for this TLS endpoint
        bom_ref_val = f"crypto/certificate/{_sensor_prefix(ep)}{ep.host}:{ep.port}"
        for c in cert_components:
            if getattr(c.bom_ref, "value", None) == bom_ref_val:
                _tls_surrogate_index[key] = c
                break

    # Now process CODE_SIGNING endpoints
    _codesign_fp_seen: dict[str, str] = {}  # fp_hex → bom_ref_value
    for ep in endpoints:
        if ep.protocol != "CODE_SIGNING":
            continue
        if not ep.cert_pubkey_alg:
            continue

        fp = _extract_fp(getattr(ep, "service_detail", None))
        surrogate = _codesign_surrogate_key(ep)

        # Cross-source reconciliation: TLS-derived cert wins
        if surrogate is not None and surrogate in _tls_surrogate_index:
            # Annotate the existing TLS cert component
            tls_cert_component = _tls_surrogate_index[surrogate]
            existing_props = list(tls_cert_component.properties or [])
            existing_props.append(
                Property(name="quirk:code-signing-eku", value="true")
            )
            tls_cert_component.properties = existing_props
            # Record fingerprint as already-seen so same-source dups are also suppressed
            if fp:
                _codesign_fp_seen.setdefault(fp, getattr(tls_cert_component.bom_ref, "value", ""))
            continue

        # Fingerprint-based same-source dedup
        if fp is not None:
            if fp in _codesign_fp_seen:
                continue  # duplicate fingerprint — already emitted
            bom_ref_val = f"crypto/certificate/codesign/{fp}"
            _codesign_fp_seen[fp] = bom_ref_val
        else:
            # No fingerprint: use host:port as fallback bom_ref (no dedup possible)
            bom_ref_val = f"crypto/certificate/codesign/{ep.host}:{ep.port}"

        # Determine algorithm refs (mirrors Pass-2 TLS pattern)
        sig_alg_ref_cs: BomRef | None = None
        if ep.cert_sig_alg:
            sig_key = _normalize_bom_ref_key(ep.cert_sig_alg)
            sig_alg_ref_cs = BomRef(value=f"crypto/algorithm/{sig_key}")

        pubkey_name_cs = ep.cert_pubkey_alg
        if ep.cert_pubkey_size:
            pubkey_name_cs = f"{ep.cert_pubkey_alg}-{ep.cert_pubkey_size}"
        pubkey_key_cs = _normalize_bom_ref_key(pubkey_name_cs)
        subject_pubkey_ref_cs = BomRef(value=f"crypto/algorithm/{pubkey_key_cs}")

        cs_cert_props = CertificateProperties(
            subject_name=ep.cert_subject,
            issuer_name=ep.cert_issuer,
            not_valid_before=ep.cert_not_before,
            not_valid_after=ep.cert_not_after,
            signature_algorithm_ref=sig_alg_ref_cs,
            subject_public_key_ref=subject_pubkey_ref_cs,
            certificate_format="X.509",
        )
        cs_cert_component = Component(
            name=f"cert:codesign:{fp or ep.host + ':' + str(ep.port)}",
            type=ComponentType.CRYPTOGRAPHIC_ASSET,
            bom_ref=bom_ref_val,
            crypto_properties=CryptoProperties(
                asset_type=CryptoAssetType.CERTIFICATE,
                certificate_properties=cs_cert_props,
            ),
        )
        cs_cert_component.properties = [
            Property(name="quirk:code-signing-eku", value="true")
        ]
        cert_components.append(cs_cert_component)
        # NOTE: we intentionally do NOT add this CODE_SIGNING-emitted component to
        # _tls_surrogate_index.  That index is strictly for TLS-derived wins; adding
        # CODE_SIGNING components there would cause same-metadata but distinct-fingerprint
        # certs to collapse incorrectly.  Fingerprint is the authoritative identity for
        # CODE_SIGNING certs; surrogate-key dedup only guards against TLS-source duplicates.

    # ------------------------------------------------------------------ #
    # Pass 3 — Protocol components                                         #
    # ------------------------------------------------------------------ #
    for ep in endpoints:
        if _is_non_inventory_row(ep):
            continue  # Phase 255 CBOM-05 D-26: not an asset
        if ep.protocol == "SSH":
            proto_bom_ref = f"crypto/protocol/ssh/{_sensor_prefix(ep)}{ep.host}:{ep.port}"

            # Reference KEX algorithm components as cipher suites
            ssh_data = _extract_ssh_algorithms(ep.ssh_audit_json)
            kex_refs: list[BomRef] = []
            for entry in ssh_data.get("kex", []):
                alg = entry.get("algorithm")
                if alg:
                    key = _normalize_bom_ref_key(alg)
                    kex_refs.append(BomRef(value=f"crypto/algorithm/{key}"))

            cipher_suites = []
            if kex_refs:
                cipher_suites.append(
                    ProtocolPropertiesCipherSuite(
                        name="SSH-KEX",
                        algorithms=kex_refs,
                    )
                )

            proto_component = Component(
                name=f"protocol:ssh:{ep.host}:{ep.port}",
                type=ComponentType.CRYPTOGRAPHIC_ASSET,
                bom_ref=proto_bom_ref,
                crypto_properties=CryptoProperties(
                    asset_type=CryptoAssetType.PROTOCOL,
                    protocol_properties=ProtocolProperties(
                        type=ProtocolPropertiesType.SSH,
                        version="2.0",
                        cipher_suites=cipher_suites if cipher_suites else None,
                    ),
                ),
            )
            protocol_components.append(proto_component)

        elif ep.protocol in PROTOCOL_PASS_SKIP_PROTOCOLS:
            # These are not TLS/SSH network protocols — no ProtocolProperties component.
            # Their cryptographic assets are captured in Pass 1 (algorithms) and Pass 2 (certificates).
            # BEARER_TOKEN added Phase 94 TOKEN-02: no ProtocolProperties (bearer is not a transport protocol).
            # CODE_SIGNING (Phase 95 CSIGN-03): no ProtocolProperties; cert dedup handled below Pass-2.
            # REST_FUZZ (Phase 96 FUZZ-01): active fuzz findings carry no TLS metadata; skipped here
            # to prevent phantom crypto/protocol/tls/{host}:{port} CBOM components.
            continue

        else:
            # TLS (default)
            proto_bom_ref = f"crypto/protocol/tls/{_sensor_prefix(ep)}{ep.host}:{ep.port}"

            # Build algorithm refs from cipher suite decomposition
            suite_algo_refs: list[BomRef] = []
            if ep.cipher_suite and ep.cipher_suite.upper() not in ("SSH", ""):
                for algo_name in _decompose_cipher_suite(ep.cipher_suite):
                    key = _normalize_bom_ref_key(algo_name)
                    suite_algo_refs.append(BomRef(value=f"crypto/algorithm/{key}"))

            cipher_suites = []
            if suite_algo_refs:
                suite_name = ep.cipher_suite or "unknown"
                cipher_suites.append(
                    ProtocolPropertiesCipherSuite(
                        name=suite_name,
                        algorithms=suite_algo_refs,
                    )
                )

            # Strip "TLSv" prefix from version
            tls_ver = ep.tls_version or ""
            tls_ver = tls_ver.replace("TLSv", "").replace("TLS ", "").strip()

            proto_component = Component(
                name=f"protocol:tls:{ep.host}:{ep.port}",
                type=ComponentType.CRYPTOGRAPHIC_ASSET,
                bom_ref=proto_bom_ref,
                crypto_properties=CryptoProperties(
                    asset_type=CryptoAssetType.PROTOCOL,
                    protocol_properties=ProtocolProperties(
                        type=ProtocolPropertiesType.TLS,
                        version=tls_ver if tls_ver else None,
                        cipher_suites=cipher_suites if cipher_suites else None,
                    ),
                ),
            )
            protocol_components.append(proto_component)

    # ------------------------------------------------------------------ #
    # Pass 4 — Hardware DEVICE parent + FIRMWARE child (CBOM-01, Ph134)   #
    # Each hw endpoint becomes a ComponentType.DEVICE (identity layer)    #
    # with one nested ComponentType.FIRMWARE child (operational detail).  #
    # ------------------------------------------------------------------ #
    if hw_devices:
        for dev in hw_devices:
            host = str(dev.get("host", "unknown"))
            port = str(dev.get("port", "0"))
            # CR-02: normalize host in bom_ref so IPv6 colons don't break uniqueness.
            safe_host = _safe_bom_ref_host(host)

            # --- Build FIRMWARE child first (operational detail layer) ---
            # CR-02: bracket IPv6 hosts in the display name to avoid ambiguous colons.
            fw_name = f"hw:[{host}]:{port}" if ":" in host else f"hw:{host}:{port}"
            fw_bom_ref = f"hw/firmware/{safe_host}:{port}"
            fw_props = [
                # CR-01: use _sanitize_hw_str() not safe_str() — safe_str() is for
                # BaseException objects only and corrupts plain strings.
                Property(name="quirk:hw-vendor",           value=_sanitize_hw_str(str(dev.get("vendor") or "Unknown"))),
                Property(name="quirk:hw-model",            value=_sanitize_hw_str(str(dev.get("model") or "Unknown"))),
                Property(name="quirk:hw-pqc-supported",    value=_sanitize_hw_str(str(dev.get("pqc_status", "unknown")))),
                Property(name="quirk:hw-remediation-tier", value=_sanitize_hw_str(str(dev.get("remediation_tier", "Tier N/A")))),
            ]
            bridge = dev.get("bridge_status")
            if bridge is not None:
                fw_props.append(Property(name="quirk:hw-bridge-status", value=_sanitize_hw_str(str(bridge))))
            # SNMP-03 / D-11: emit sysObjectID only when both sysdescr and a non-empty
            # sysobjectid are present — avoids an empty-string property that consumers
            # cannot distinguish from a device with a blank OID.
            snmp_oid = dev.get("snmp_sysobjectid")
            if dev.get("snmp_sysdescr") is not None and snmp_oid:
                fw_props.append(Property(
                    name="quirk:hw-snmp-oid",
                    value=snmp_oid,
                ))
            # SNMPV3-02 / Phase 139: emit SNMPv3 negotiated version/protocol
            # metadata only when present — protocol NAMES only, never secrets.
            snmp_version = dev.get("snmp_version")
            if snmp_version:
                fw_props.append(Property(
                    name="quirk:hw-snmp-version",
                    value=_sanitize_hw_str(str(snmp_version)),
                ))
                snmp_auth_protocol = dev.get("snmp_auth_protocol")
                if snmp_auth_protocol:
                    fw_props.append(Property(
                        name="quirk:hw-snmp-auth-protocol",
                        value=_sanitize_hw_str(str(snmp_auth_protocol)),
                    ))
                snmp_priv_protocol = dev.get("snmp_priv_protocol")
                if snmp_priv_protocol:
                    fw_props.append(Property(
                        name="quirk:hw-snmp-priv-protocol",
                        value=_sanitize_hw_str(str(snmp_priv_protocol)),
                    ))
            # OTICS-05 / Phase 141: emit Modbus/BACnet vendor/model/firmware
            # metadata only when present, mirroring the SNMP conditional-emit
            # pattern above (CR-01: use _sanitize_hw_str, not safe_str).
            modbus_vendor = dev.get("modbus_vendor")
            if modbus_vendor:
                fw_props.append(Property(
                    name="quirk:hw-modbus-vendor",
                    value=_sanitize_hw_str(str(modbus_vendor)),
                ))
                modbus_model = dev.get("modbus_model")
                if modbus_model:
                    fw_props.append(Property(
                        name="quirk:hw-modbus-model",
                        value=_sanitize_hw_str(str(modbus_model)),
                    ))
                modbus_firmware = dev.get("modbus_firmware")
                if modbus_firmware:
                    fw_props.append(Property(
                        name="quirk:hw-modbus-firmware",
                        value=_sanitize_hw_str(str(modbus_firmware)),
                    ))
            bacnet_vendor = dev.get("bacnet_vendor")
            if bacnet_vendor:
                fw_props.append(Property(
                    name="quirk:hw-bacnet-vendor",
                    value=_sanitize_hw_str(str(bacnet_vendor)),
                ))
                bacnet_model = dev.get("bacnet_model")
                if bacnet_model:
                    fw_props.append(Property(
                        name="quirk:hw-bacnet-model",
                        value=_sanitize_hw_str(str(bacnet_model)),
                    ))
                bacnet_firmware = dev.get("bacnet_firmware")
                if bacnet_firmware:
                    fw_props.append(Property(
                        name="quirk:hw-bacnet-firmware",
                        value=_sanitize_hw_str(str(bacnet_firmware)),
                    ))
            # CVE-01 / Phase 142: emit curated CVE correlation metadata only
            # when present, mirroring the Modbus/BACnet conditional-emit
            # pattern above (CR-01: use _sanitize_hw_str, not safe_str).
            cve_matches = dev.get("cve_matches")
            if cve_matches:
                fw_props.append(Property(
                    name="quirk:hw-cve-ids",
                    value=_sanitize_hw_str(",".join(m["cve_id"] for m in cve_matches)),
                ))
                cve_confidence = dev.get("cve_confidence")
                if cve_confidence:
                    fw_props.append(Property(
                        name="quirk:hw-cve-confidence",
                        value=_sanitize_hw_str(str(cve_confidence)),
                    ))
            firmware_child = Component(
                name=fw_name,
                type=ComponentType.FIRMWARE,
                bom_ref=fw_bom_ref,
                properties=fw_props,
            )

            # --- Build DEVICE parent (identity/summary layer) ---
            # D-05: name = "Vendor Model"; fallback when both are "Unknown" (D-05).
            # Phase 253 D-04: a missing model/vendor is None, not absent;
            # `or` (not a .get default) keeps "None" out of the name.
            vendor_raw = str(dev.get("vendor") or "Unknown")
            model_raw = str(dev.get("model") or "Unknown")
            if vendor_raw == "Unknown" and model_raw == "Unknown":
                device_name = f"Unknown Device at {host}:{port}"
            else:
                device_name = f"{vendor_raw} {model_raw}"
            # D-08: DEVICE carries only quirk:hw-tier — the summary tier property.
            tier_val = _sanitize_hw_str(str(dev.get("remediation_tier", "Tier N/A")))
            device_props = [Property(name="quirk:hw-tier", value=tier_val)]
            device_bom_ref = f"hw/device/{safe_host}:{port}"
            # D-07: include version only when non-empty.
            version_raw = dev.get("version")
            device_version = version_raw if version_raw else None
            device = Component(
                name=device_name,
                type=ComponentType.DEVICE,
                bom_ref=device_bom_ref,
                version=device_version,
                properties=device_props,
                components=[firmware_child],
            )
            hw_components.append(device)

    # ------------------------------------------------------------------ #
    # Assemble Bom                                                         #
    # ------------------------------------------------------------------ #
    all_components = (
        list(algo_registry.values()) + cert_components + protocol_components + hw_components
    )

    root_component = Component(
        name="QU.I.R.K.",
        type=ComponentType.APPLICATION,
        version=PLATFORM_VERSION,
    )

    # D-06 / SCORE-CBOM-01: attach affirmative no-crypto markers accumulated during Pass-1
    for note in dict.fromkeys(coverage_notes):  # Phase 263: attach each note once
        _emit_coverage_note(root_component, note)

    metadata = BomMetaData(
        timestamp=datetime.now(timezone.utc),
        component=root_component,
    )

    # Build dependency graph: root depends on all top-level components;
    # each DEVICE depends on its nested FIRMWARE child so CycloneDX consumers
    # traversing the dependency graph don't see FIRMWARE nodes as orphans.
    child_deps = [Dependency(ref=c.bom_ref) for c in all_components]
    root_dep = Dependency(ref=root_component.bom_ref, dependencies=child_deps)
    device_fw_deps = [
        Dependency(ref=c.bom_ref, dependencies=[Dependency(ref=fw.bom_ref) for fw in c.components])
        for c in all_components
        if getattr(c, "type", None) == ComponentType.DEVICE and c.components
    ]

    # ------------------------------------------------------------------ #
    # Pass 5 — VEX entries from remediation items (Phase 181 SURF-01)    #
    # Mirrors Pass 4's `if hw_devices:` gating idiom above.               #
    # ------------------------------------------------------------------ #
    vex_entries: list[Vulnerability] = []
    if remediation_items:
        for item in remediation_items:
            entry = _make_vex_entry(item)
            if entry is not None:
                vex_entries.append(entry)

    return Bom(
        components=all_components,
        metadata=metadata,
        dependencies=[root_dep] + device_fw_deps,
        vulnerabilities=vex_entries or None,
    )
