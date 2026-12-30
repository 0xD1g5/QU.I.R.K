"""Code-signing certificate inventory via LDAP ``userCertificate`` (filtered
to the CodeSigning EKU) and in-process EKU check on already-captured TLS
endpoints. Read-only; no network I/O beyond LDAP bind. No impacket.

Phase 95 — CSIGN-01, CSIGN-02.

CSIGN-01: Discovers code-signing certificates from two passive sources:
  1. LDAP ``userCertificate`` attributes on configured targets, filtered
     to entries that carry the CodeSigning EKU (OID 1.3.6.1.5.5.7.3.3).
  2. Already-captured TLS ``CryptoEndpoint`` objects checked in-process
     for the CodeSigning EKU (reads ``cert_eku_oids``);
     no new network fetch is performed.

CSIGN-02: Certificates with weak algorithms (RSA<2048, EC<256, SHA-1 sig
hash) are classified HIGH.

Protocol label: ``CODE_SIGNING`` (UPPERCASE; all downstream consumers —
CBOM builder, evidence, scoring, resume logic — key on exact string match).
"""
from __future__ import annotations

try:
    import ldap3
    LDAP3_AVAILABLE = True
except ImportError:  # pragma: no cover - import guard
    LDAP3_AVAILABLE = False

import json
import logging
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.x509 import (
    load_der_x509_certificate,
    load_pem_x509_certificate,
    ExtendedKeyUsage,
)
from cryptography.x509.oid import ExtendedKeyUsageOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, ec
from quirk.models import CryptoEndpoint
from quirk.util.weak_crypto import is_rsa_key_alg, is_weak_cipher
from quirk.util.log_text import strip_control_chars
from quirk.util.safe_exc import safe_str
from quirk.util.target_trust import AmbiguousTargetError, SHAPE_LDAP, parse_target
from quirk.scanner.adcs_scanner import _read_attr
from quirk.scanner.ldap_transport import make_tls, target_uses_tls
from quirk.scanner.target_outcome import (
    OUTCOME_AUTH_FAILED,
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_UNREACHABLE,
    TargetOutcomeContractError,
    redact_target,
)

# Module-level logger (mirror smime_scanner / adcs_scanner pattern)
logger = logging.getLogger(__name__)

# Protocol label — UPPERCASE.  ALL downstream consumers key on exact match.
CODE_SIGNING = "CODE_SIGNING"

# EKU OID for code signing: 1.3.6.1.5.5.7.3.3
EKU_CODE_SIGNING = ExtendedKeyUsageOID.CODE_SIGNING

# LDAP attribute — only the standard RFC 4523 attribute (NOT userSMIMECertificate)
_CODESIGN_ATTRS = ("userCertificate",)

# CodeSigning EKU OID as a dotted string (for cert_eku_oids lookup)
_CODE_SIGNING_OID = EKU_CODE_SIGNING.dotted_string  # "1.3.6.1.5.5.7.3.3"


# ---------------------------------------------------------------------------
# EKU detection helper
# ---------------------------------------------------------------------------

def _has_codesigning_eku(cert_obj: "x509.Certificate") -> bool:
    """Return True if the certificate carries the CodeSigning EKU
    (OID 1.3.6.1.5.5.7.3.3). Returns False on missing extension or error.
    """
    try:
        eku_ext = cert_obj.extensions.get_extension_for_class(ExtendedKeyUsage)
        return EKU_CODE_SIGNING in eku_ext.value
    except x509.ExtensionNotFound:
        return False
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Certificate parsing
# ---------------------------------------------------------------------------

def _parse_codesign_cert(cert_bytes: bytes) -> "dict | None":
    """Parse a certificate as DER first, fallback to PEM on failure.

    Returns a dict with parsed fields or ``None`` on parse failure.
    Mirrors ``_parse_smime_cert()`` from smime_scanner.py.
    """
    cert = None
    try:
        cert = load_der_x509_certificate(cert_bytes)
    except Exception as exc_der:
        logger.debug("CODESIGN DER parse failed, attempting PEM: %s", safe_str(exc_der))
        try:
            cert = load_pem_x509_certificate(cert_bytes)
        except Exception as exc_pem:
            logger.debug("CODESIGN PEM parse also failed: %s", safe_str(exc_pem))
            return None

    pub = cert.public_key()
    if isinstance(pub, rsa.RSAPublicKey):
        key_alg = "RSA"
        key_bits = pub.key_size
    elif isinstance(pub, ec.EllipticCurvePublicKey):
        key_alg = "ECDSA"
        key_bits = pub.key_size
    else:
        key_alg = "UNKNOWN"
        key_bits = None

    try:
        sig_hash = cert.signature_hash_algorithm.name if cert.signature_hash_algorithm else ""
    except Exception:
        sig_hash = ""

    not_after = cert.not_valid_after_utc
    expired = not_after < datetime.now(timezone.utc)

    # SHA-256 fingerprint for CBOM dedup — embedded in service_detail
    fingerprint = cert.fingerprint(hashes.SHA256()).hex()

    try:
        subject = cert.subject.rfc4514_string()
    except Exception:
        subject = ""

    return {
        "key_alg": key_alg,
        "key_bits": key_bits,
        "sig_hash": sig_hash,
        "serial": format(cert.serial_number, "x"),
        "subject": subject,
        "not_after": not_after.isoformat(),
        "not_after_dt": not_after,  # datetime for the cert_not_after ORM column (CR-01)
        "expired": expired,
        "fingerprint": fingerprint,
        "_cert_obj": cert,  # kept in-memory only; not serialised into JSON
    }


# ---------------------------------------------------------------------------
# Severity classification
# ---------------------------------------------------------------------------

def _classify_codesign_severity(parsed: dict) -> "tuple[str | None, list[str]]":
    """Classify a parsed cert dict into (severity, reasons).

    HIGH for: SHA-1 sig hash (via is_weak_cipher), RSA<2048, EC<256, or expired.
    MEDIUM for: approaching expiry (0–90 days remaining, not yet expired).
    SAFE (None) when no weak indicators and no expiry concern.

    Phase 99 D-07/D-08: expiry is an independent reason that stacks with
    weak-crypto reasons. A SAFE-crypto-but-expired cert emits HIGH.

    NOTE: EC<256 is handled inline (NOT via is_weak_cipher — adding an
    "ECDSA-256" token to _WEAK_CIPHER_TOKENS would incorrectly match
    "AES-256" via substring). This matches the pattern in adcs_scanner.py.
    """
    reasons: list[str] = []

    # SHA-1 and other weak sig hashes via centralised predicate
    if is_weak_cipher(parsed.get("sig_hash") or ""):
        reasons.append("weak-signing-alg")

    key_alg = (parsed.get("key_alg") or "").upper()
    key_bits = parsed.get("key_bits")

    # RSA key-size check (threshold: <2048 bits). Phase 277 D-13: an RSA-PSS key
    # copied from a TLS leaf counts as RSA (is_rsa_key_alg); the file parser here
    # still reports a PSS key as plain RSA (D-28).
    if is_rsa_key_alg(key_alg) and isinstance(key_bits, int) and key_bits < 2048:
        reasons.append("weak-rsa-key")

    # EC key-size check (threshold: <256 bits) — inline, NOT via is_weak_cipher
    if key_alg == "ECDSA" and isinstance(key_bits, int) and key_bits < 256:
        reasons.append("weak-ec-key")

    # Phase 99 D-07/D-08: independent expiry branch (stacks with weak-crypto).
    # Normalise datetime to UTC before subtraction (mirror findings_evaluator L544-546).
    expired: bool = parsed.get("expired") or False
    not_after_dt = parsed.get("not_after_dt")
    if expired:
        reasons.append("expired")
    elif not_after_dt is not None:
        # Ensure tz-aware comparison
        if not_after_dt.tzinfo is None:
            not_after_utc = not_after_dt.replace(tzinfo=timezone.utc)
        else:
            not_after_utc = not_after_dt.astimezone(timezone.utc)
        now_utc = datetime.now(timezone.utc)
        days_remaining = (not_after_utc - now_utc).total_seconds() / 86400
        if 0 <= days_remaining <= 90:
            reasons.append("approaching-expiry")

    if not reasons:
        return None, reasons

    # expired or any weak-crypto reason → HIGH; approaching-expiry only → MEDIUM
    if "expired" in reasons or any(
        r in reasons for r in ("weak-signing-alg", "weak-rsa-key", "weak-ec-key")
    ):
        return "HIGH", reasons
    return "MEDIUM", reasons


# ---------------------------------------------------------------------------
# LDAP helpers (copied verbatim from smime_scanner.py)
# ---------------------------------------------------------------------------

def _realm_to_base_dn(realm: str) -> str:
    """Convert a Kerberos realm (e.g. ``QUIRK.LAB``) to an LDAP base DN
    (``DC=quirk,DC=lab``). Empty input returns empty string.
    """
    if not realm:
        return ""
    parts = [p for p in realm.split(".") if p]
    if not parts:
        return ""
    return ",".join(f"DC={p.lower()}" for p in parts)


def _parse_target(target) -> "tuple[str, int, str | None]":
    """Normalize a target into (host, port, realm).

    Accepts:
      - ``ldap://host:port`` / ``ldaps://host:port`` URL strings
      - bare ``host`` / ``host:port`` strings (read by the trust gate's parser;
        a value it rejects raises AmbiguousTargetError)
      - SimpleNamespace-style objects with attributes
        ``host``, optional ``port``, optional ``realm``.
    """
    realm = None
    if hasattr(target, "host"):
        host = getattr(target, "host")
        port = int(getattr(target, "port", 389) or 389)
        realm = getattr(target, "realm", None)
        return str(host), port, realm

    parsed = parse_target(str(target), SHAPE_LDAP)
    return parsed.host, parsed.port, realm


# 235.3 review A-WR-04: LDAP result codes meaning "the server answered and
# refused this bind" (strongerAuthRequired 8, confidentialityRequired 13,
# inappropriateAuthentication 48, invalidCredentials 49,
# insufficientAccessRights 50, unwillingToPerform 53, authMethodNotSupported 7).
_LDAP_AUTH_CODES = frozenset({7, 8, 13, 48, 49, 50, 53})


def _ldap_failure_outcome(exc, *, have_creds: bool = False) -> "tuple[str, str]":
    """Classify an LDAP bind/connect failure (235.3 D-06).

    A bind the server refused (``_LDAP_AUTH_CODES`` / invalidCredentials) is
    ``auth_failed`` when credentials were presented and
    ``missing_credentials`` for an anonymous bind; anything else is
    ``unreachable``.
    """
    code = getattr(exc, "result_code", None)
    if code is None:
        res = getattr(exc, "result", None)
        if isinstance(res, dict):
            code = res.get("result")
    if code in _LDAP_AUTH_CODES or "invalidcredentials" in str(exc).lower():
        if have_creds:
            return OUTCOME_AUTH_FAILED, safe_str(exc)
        return (
            OUTCOME_MISSING_CREDENTIALS,
            f"server refused anonymous bind (LDAP result {code}): {safe_str(exc)}",
        )
    return OUTCOME_UNREACHABLE, safe_str(exc)


class _BindRejected(Exception):
    """Anonymous bind returned False; carries the LDAP result code."""

    def __init__(self, message: str, result_code=None):
        super().__init__(message)
        self.result_code = result_code


def _bind_and_search_codesign(
    host: str, port: int, base_dn: str, timeout: int, *, use_ssl: bool = False,
):
    """Anonymous LDAP bind + paged search for userCertificate entries.

    Search filter is the hardcoded literal ``(userCertificate=*)`` — no
    user-controlled DN or filter interpolation (T-95-01 / LDAP injection
    mitigation).

    Returns a generator of entry dicts or raises on bind/search failure
    (caller handles exceptions and emits an error CryptoEndpoint).

    paged_size=500 bounds entries per page (T-95-02 / DoS mitigation).
    """
    # Phase 239 TRUST-02: follow no referral. ldap3 defaults to following one to any host and
    # re-binding there, and the trusted-targets gate never checked that host.
    server = ldap3.Server(
        host, port=port, get_info=ldap3.ALL, connect_timeout=timeout,
        allowed_referral_hosts=[], use_ssl=use_ssl,
        # Anonymous bind: no secret is sent, so the certificate is not verified.
        tls=make_tls(ldap3, host, verify=False) if use_ssl else None,
    )
    conn = ldap3.Connection(
        server,
        authentication=ldap3.ANONYMOUS,
        receive_timeout=timeout,
        auto_referrals=False,
    )
    if not conn.bind():
        logger.warning("CODESIGN: anonymous bind rejected on %s:%d", host, port)
        res = getattr(conn, "result", None)
        raise _BindRejected(
            "anonymous bind rejected",
            res.get("result") if isinstance(res, dict) else None,
        )
    return conn.extend.standard.paged_search(
        search_base=base_dn,
        search_filter="(userCertificate=*)",
        search_scope=ldap3.SUBTREE,
        attributes=list(_CODESIGN_ATTRS) + ["cn", "uid"],
        paged_size=500,
        generator=True,
    )


# ---------------------------------------------------------------------------
# Public scanner functions
# ---------------------------------------------------------------------------

def scan_codesign_from_ldap(
    targets: list,
    timeout: int = 10,
    logger=None,
    session_start=None,
    *,
    search_base: "str | None" = None,
    outcomes=None,
) -> list:
    """Scan LDAP targets for code-signing certificates (CSIGN-01).

    For each target, anonymously bind and page through entries containing
    ``userCertificate``. Each certificate value is parsed independently
    and checked for the CodeSigning EKU. Entries without the EKU are
    silently skipped. One ``CryptoEndpoint`` with ``protocol="CODE_SIGNING"``
    is emitted per *non-SAFE* certificate (CSIGN-02: HIGH for weak algorithms).

    On bind/search failure, an error CryptoEndpoint with ``scan_error`` is
    appended and scanning continues to the next target.

    All logging of LDAP-derived strings and exceptions routes through
    ``safe_str()`` (T-95-03 / information-disclosure mitigation).

    ``outcomes`` (235.3 D-05) is an optional per-target outcome sink, keyed by
    the raw configured target. Only this LDAP path records outcomes: the
    TLS-EKU sub-path (``scan_codesign_from_tls_endpoints``) does no I/O, so per
    235.3 P-03 it records none.
    """
    log = logger or logging.getLogger(__name__)
    if not LDAP3_AVAILABLE:
        log.warning("ldap3 not installed — CODESIGN scanning disabled")
        return []

    now = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    results: list = []

    for target in targets:
        try:
            host, port, realm = _parse_target(target)
        except AmbiguousTargetError:
            log.warning(
                "CODESIGN: target %s does not read as one host and port; not probed",
                redact_target(target),
            )
            if outcomes is not None:
                outcomes.record(
                    target, OUTCOME_UNREACHABLE,
                    "not-probed: target value does not read as one host and port",
                    row_emitted=False,
                )
            continue
        base_dn = search_base or _realm_to_base_dn(realm or "")
        if not base_dn:
            if outcomes is not None:
                outcomes.record(
                    target, OUTCOME_UNREACHABLE,
                    "no search base (realm) configured", row_emitted=False,
                )
            log.warning(
                "CODESIGN: no search base for target %s (no realm; pass search_base=)",
                strip_control_chars(host),
            )
            continue

        try:
            entries = _bind_and_search_codesign(
                host, port, base_dn, timeout, use_ssl=target_uses_tls(target),
            )
        except TargetOutcomeContractError:
            raise
        except _BindRejected as exc:
            # Rejected bind: historically no row; keep that, record the outcome.
            if outcomes is not None:
                kind, why = _ldap_failure_outcome(exc)
                outcomes.record(target, kind, why, row_emitted=False)
            continue
        except Exception as exc:
            if outcomes is not None:
                kind, why = _ldap_failure_outcome(exc)
                outcomes.record(target, kind, why, row_emitted=True)
            log.warning(
                "CODESIGN: bind/search failed for %s:%d: %s",
                strip_control_chars(host),
                port,
                safe_str(exc),
            )
            err_ep = CryptoEndpoint(
                host=host,
                port=port,
                protocol=CODE_SIGNING,
                service_detail=f"codesign-unreachable|base={strip_control_chars(base_dn)}",
                scan_error=safe_str(exc),
                scan_error_category="exception",
                scanned_at=now,
            )
            results.append(err_ep)
            continue

        if outcomes is not None:
            outcomes.answered(target)

        for entry in entries:
            # Filter to searchResEntry only — paged_search may yield refs/controls
            if not isinstance(entry, dict):
                continue
            if entry.get("type") and entry.get("type") != "searchResEntry":
                continue
            raw = entry.get("raw_attributes") or {}
            user_dn = entry.get("dn") or ""

            for attr_name in _CODESIGN_ATTRS:
                cert_values = _read_attr(raw, attr_name)
                for cert_bytes in cert_values:
                    if not isinstance(cert_bytes, (bytes, bytearray)):
                        continue

                    parsed = _parse_codesign_cert(bytes(cert_bytes))
                    if parsed is None:
                        log.warning(
                            "CODESIGN: cert parse failed for %s (%s)",
                            strip_control_chars(user_dn),
                            attr_name,
                        )
                        continue

                    # CSIGN-01: filter — skip certs without CodeSigning EKU
                    cert_obj = parsed.pop("_cert_obj", None)
                    if cert_obj is None or not _has_codesigning_eku(cert_obj):
                        continue

                    # CSIGN-02: weak-algorithm classification
                    severity, reasons = _classify_codesign_severity(parsed)
                    if severity is None:
                        # SAFE cert — no finding emitted
                        continue

                    fp = parsed["fingerprint"]
                    detail = (
                        f"{strip_control_chars(user_dn)}"
                        f"|attr={attr_name}"
                        f"|serial={parsed['serial']}"
                        f"|fingerprint={fp}"
                        f"|weak"
                    )

                    # Exclude non-JSON-serializable keys (cert object + datetime) from the blob.
                    _skip = {"fingerprint", "_cert_obj", "not_after_dt"}
                    scan_dict = {k: v for k, v in parsed.items() if k not in _skip}
                    scan_dict["fingerprint"] = fp
                    scan_dict["reasons"] = reasons
                    scan_dict["attr"] = attr_name
                    scan_dict["user_dn"] = strip_control_chars(user_dn)

                    ep = CryptoEndpoint(
                        host=host,
                        port=port,
                        protocol=CODE_SIGNING,
                        cert_pubkey_alg=parsed["key_alg"],
                        cert_pubkey_size=parsed["key_bits"],
                        cert_sig_alg=parsed.get("sig_hash") or None,
                        # CR-01: populate the ORM columns the CBOM surrogate-key dedup reads.
                        cert_subject=parsed.get("subject") or None,
                        cert_not_after=parsed.get("not_after_dt"),
                        service_detail=detail,
                        severity=severity,
                        codesign_scan_json=json.dumps(scan_dict),
                        scanned_at=now,
                    )
                    results.append(ep)

    return results


def scan_codesign_from_tls_endpoints(
    tls_endpoints: list,
    session_start=None,
    logger=None,
) -> list:
    """Check already-captured TLS endpoints in-process for the CodeSigning EKU.

    No new network I/O is performed (CSIGN-01 in-process path). Reads EKU OIDs
    from ``ep.cert_eku_oids`` (comma-separated) if present, else skips.

    When the CodeSigning EKU OID (1.3.6.1.5.5.7.3.3) is found, emits a
    CODE_SIGNING CryptoEndpoint. Since raw DER is not stored in TLS endpoints,
    the surrogate compound key (cert_subject + cert_pubkey_alg + cert_not_after)
    is embedded in service_detail instead of a SHA-256 fingerprint (RESEARCH
    OQ1 resolution — TLS path uses surrogate-key dedup).

    For weak-algorithm classification: uses cert_pubkey_alg/cert_pubkey_size and
    cert_sig_alg from the TLS CryptoEndpoint directly.
    """
    log = logger or logging.getLogger(__name__)
    now = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    results: list = []

    for ep in tls_endpoints:
        # Phase 230 DETECT-01: leaf EKU OIDs from the dedicated persisted column
        eku_oids = (getattr(ep, "cert_eku_oids", None) or "").split(",")

        if _CODE_SIGNING_OID not in eku_oids:
            continue

        # Perform severity classification on TLS endpoint metadata
        # Build a pseudo-parsed dict matching _classify_codesign_severity's interface.
        # Phase 99 D-09: include not_after_dt + expired so expiry branch fires on TLS path.
        ep_not_after = getattr(ep, "cert_not_after", None)
        if ep_not_after is not None:
            # Normalise to UTC (mirror findings_evaluator L544-546)
            if ep_not_after.tzinfo is None:
                ep_not_after_utc = ep_not_after.replace(tzinfo=timezone.utc)
            else:
                ep_not_after_utc = ep_not_after.astimezone(timezone.utc)
            ep_expired = ep_not_after_utc < datetime.now(timezone.utc)
        else:
            ep_not_after_utc = None
            ep_expired = False

        pseudo_parsed = {
            "sig_hash": getattr(ep, "cert_sig_alg", None) or "",
            "key_alg": (getattr(ep, "cert_pubkey_alg", None) or "").upper(),
            "key_bits": getattr(ep, "cert_pubkey_size", None),
            # Phase 99 D-09: expiry fields so _classify_codesign_severity fires
            "not_after_dt": ep_not_after_utc,
            "expired": ep_expired,
        }
        severity, reasons = _classify_codesign_severity(pseudo_parsed)

        # Build surrogate service_detail (no fingerprint available from TLS metadata)
        cert_subject = getattr(ep, "cert_subject", None) or ""
        key_alg = getattr(ep, "cert_pubkey_alg", None) or ""
        not_after = getattr(ep, "cert_not_after", None)
        not_after_str = not_after.isoformat() if not_after else "unknown"
        surrogate_key = f"{cert_subject}|{key_alg}|{not_after_str}"

        detail = f"tls-eku-check|{ep.host}:{ep.port}|surrogate={surrogate_key}"
        if severity == "HIGH":
            detail += "|weak"

        # Phase 99 D-09: exclude not_after_dt (datetime, not JSON-serializable).
        # The 'expired' bool and reasons list are sufficient for evaluate_codesign_endpoints.
        scan_dict = {
            k: v for k, v in pseudo_parsed.items() if k != "not_after_dt"
        }
        scan_dict.update({
            "reasons": reasons,
            "source": "tls-eku-check",
            "host": ep.host,
            "port": ep.port,
        })

        code_ep = CryptoEndpoint(
            host=ep.host,
            port=ep.port,
            protocol=CODE_SIGNING,
            cert_pubkey_alg=getattr(ep, "cert_pubkey_alg", None),
            cert_pubkey_size=getattr(ep, "cert_pubkey_size", None),
            cert_sig_alg=getattr(ep, "cert_sig_alg", None),
            # CR-01: carry the subject + not_after ORM columns through so the CBOM
            # surrogate-key dedup (cert_subject, cert_pubkey_alg, cert_not_after) matches
            # the TLS-derived component built from this same endpoint (TLS wins, we annotate).
            cert_subject=getattr(ep, "cert_subject", None),
            cert_not_after=getattr(ep, "cert_not_after", None),
            service_detail=detail,
            severity=severity,
            codesign_scan_json=json.dumps(scan_dict),
            scanned_at=now,
        )
        results.append(code_ep)

    return results
