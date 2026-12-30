"""Active Directory Certificate Services (AD CS) enumeration via
authenticated LDAP. This scanner performs read-only LDAP enumeration
of AD CS configuration. No certificate enrollment, no template
creation, no CSR generation, no write operations under any code path.
Enforced by tests/test_adcs_ast_gate.py (ADCS-09) and
tests/test_adcs_no_writes.py.

Phase 80 — ADCS-01 ... ADCS-08. Enumerates CA configurations under
CN=Public Key Services,CN=Services,CN=Configuration,<root-DN> and
certificate templates under CN=Certificate Templates,...; classifies
msPKI-* attributes for ESC1-ESC8 observable misconfigurations.
"""
from __future__ import annotations

try:
    import ldap3
    LDAP3_AVAILABLE = True
except ImportError:  # pragma: no cover - import guard
    LDAP3_AVAILABLE = False

import json
import logging
import re
from collections.abc import Mapping
from datetime import datetime, timezone

from cryptography.x509 import load_der_x509_certificate
from cryptography.hazmat.primitives.asymmetric import rsa, ec

from quirk.models import CryptoEndpoint
from quirk.util.weak_crypto import is_weak_cipher
from quirk.util.safe_exc import safe_str
from quirk.util.target_trust import AmbiguousTargetError, SHAPE_LDAP, parse_target
from quirk.scanner.ldap_transport import (
    CAUSE_CERT_NOT_VERIFIED,
    CAUSE_INSECURE_TRANSPORT,
    LdapTransportRefused,
    is_certificate_failure,
    make_tls,
    target_uses_tls,
)
from quirk.scanner.target_outcome import (
    OUTCOME_AUTH_FAILED,
    OUTCOME_INVALID_CONFIG,
    OUTCOME_MISSING_CREDENTIALS,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_UNREACHABLE,
    TargetOutcomeContractError,
    redact_target,
)

# Module-level logger (mirror smime_scanner / saml_scanner / kerberos_scanner pattern)
logger = logging.getLogger(__name__)

# ============================================================================
# ESC bitmask constants (RESEARCH Pattern 2 — verified against [MS-CRTD] §2.4.*)
# ============================================================================

# msPKI-Certificate-Name-Flag (DWORD)
CT_FLAG_ENROLLEE_SUPPLIES_SUBJECT          = 0x00000001  # ESC1
CT_FLAG_ENROLLEE_SUPPLIES_SUBJECT_ALT_NAME = 0x00010000  # ESC1 variant

# msPKI-Enrollment-Flag
CT_FLAG_NO_SECURITY_EXTENSION              = 0x00080000  # ESC2 / ESC9 territory
CT_FLAG_AUTO_ENROLLMENT                    = 0x00000020
CT_FLAG_PEND_ALL_REQUESTS                  = 0x00000002  # mitigating bit

# Application Policy / EKU OIDs
EKU_CLIENT_AUTH        = "1.3.6.1.5.5.7.3.2"
EKU_PKINIT_CLIENT_AUTH = "1.3.6.1.5.2.3.4"
EKU_SMART_CARD_LOGON   = "1.3.6.1.4.1.311.20.2.2"
EKU_CERT_REQUEST_AGENT = "1.3.6.1.4.1.311.20.2.1"
EKU_ANY_PURPOSE        = "2.5.29.37.0"
EKU_SUBORDINATE_CA     = "1.3.6.1.5.5.7.3.9"

# ESC classes that are not observable from LDAP attributes alone (D-80-R8)
_COVERAGE_GAP_ESCS = ("ESC4", "ESC5", "ESC7", "ESC8")


def _realm_to_base_dn(realm: str) -> str:
    """Convert a realm (``QUIRK.LAB``) to an LDAP base DN
    (``DC=quirk,DC=lab``). Empty input returns empty string. Mirrors
    ``smime_scanner._realm_to_base_dn``.
    """
    if not realm:
        return ""
    parts = [p for p in realm.split(".") if p]
    if not parts:
        return ""
    return ",".join(f"DC={p.lower()}" for p in parts)


def _parse_target(target) -> "tuple[str, int, str | None]":
    """Normalize a target into (host, port, realm). Mirrors
    ``smime_scanner._parse_target``.
    """
    realm = None
    if hasattr(target, "host"):
        host = getattr(target, "host")
        port = int(getattr(target, "port", 389) or 389)
        realm = getattr(target, "realm", None)
        return str(host), port, realm

    parsed = parse_target(str(target), SHAPE_LDAP)
    return parsed.host, parsed.port, realm


def _parse_ca_cert(der_bytes: bytes) -> "dict | None":
    """Parse a ``cACertificate`` value (always DER per [MS-CRTD] §2.21).
    Returns ``{key_alg, key_bits, sig_hash, serial, not_after, expired}``
    or ``None`` on parse failure. No PEM fallback (RESEARCH Pattern 3).
    """
    try:
        cert = load_der_x509_certificate(der_bytes)
    except Exception as exc:
        logger.debug("ADCS CA cert parse failed: %s", safe_str(exc))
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

    return {
        "key_alg": key_alg,
        "key_bits": key_bits,
        "sig_hash": sig_hash,
        "serial": format(cert.serial_number, "x"),
        "not_after": not_after.isoformat(),
        "expired": expired,
    }


def _decode_attr_list(raw_value) -> list:
    """Decode an LDAP multi-valued attribute that may contain bytes,
    handling Pitfall 7 (bytes→str decode for OID list attrs).
    """
    if not raw_value:
        return []
    out = []
    for v in raw_value:
        if isinstance(v, (bytes, bytearray)):
            try:
                out.append(v.decode("utf-8"))
            except UnicodeDecodeError:
                out.append(v.decode("latin-1", errors="replace"))
        else:
            out.append(str(v))
    return out


def _scalar(raw_value, default=0):
    """Decode a single-valued attribute that may arrive as ``[b"1"]``
    or ``[1]`` or ``1`` or ``None``. Handles Pitfall 3 (``int(... or 0)``).
    """
    if raw_value is None:
        return default
    if isinstance(raw_value, list):
        if not raw_value:
            return default
        raw_value = raw_value[0]
    if isinstance(raw_value, (bytes, bytearray)):
        try:
            raw_value = raw_value.decode("utf-8")
        except UnicodeDecodeError:
            raw_value = raw_value.decode("latin-1", errors="replace")
    return raw_value


def _classify_template_escs(entry: dict) -> "list[tuple[str, str, list[str]]]":
    """Return list of (esc_id, severity, reasons) for one template entry.
    LDAP-observable subset only — emits ESC1/ESC2/ESC3/ESC6. The caller
    emits ADCS-COVERAGE-GAP for ESC4/ESC5/ESC7/ESC8 (D-80-R8).
    """
    findings: list = []
    try:
        name_flag = int(_scalar(entry.get("msPKI-Certificate-Name-Flag"), 0) or 0)
    except (TypeError, ValueError):
        name_flag = 0
    try:
        enroll_flag = int(_scalar(entry.get("msPKI-Enrollment-Flag"), 0) or 0)
    except (TypeError, ValueError):
        enroll_flag = 0
    try:
        ra_sig = int(_scalar(entry.get("msPKI-RA-Signature"), 0) or 0)
    except (TypeError, ValueError):
        ra_sig = 0

    app_policies = _decode_attr_list(entry.get("msPKI-Certificate-Application-Policy"))
    ekus = _decode_attr_list(entry.get("pKIExtendedKeyUsage"))

    pending = bool(enroll_flag & CT_FLAG_PEND_ALL_REQUESTS)
    client_auth_eku = any(
        o in ekus for o in (EKU_CLIENT_AUTH, EKU_PKINIT_CLIENT_AUTH, EKU_SMART_CARD_LOGON)
    )

    # ESC1: ENROLLEE_SUPPLIES_SUBJECT + client-auth EKU + no RA signature.
    if (name_flag & CT_FLAG_ENROLLEE_SUPPLIES_SUBJECT) and client_auth_eku \
            and ra_sig == 0 and not pending:
        findings.append((
            "ESC1", "HIGH",
            ["enrollee-supplies-subject", "client-auth-eku", "no-ra-signature"],
        ))

    # ESC2: NO_SECURITY_EXTENSION enrollment bit OR any-purpose EKU.
    if (enroll_flag & CT_FLAG_NO_SECURITY_EXTENSION):
        findings.append(("ESC2", "HIGH", ["no-security-extension"]))
    elif EKU_ANY_PURPOSE in app_policies or EKU_ANY_PURPOSE in ekus:
        findings.append(("ESC2", "HIGH", ["any-purpose-eku"]))

    # ESC3: cert-request-agent EKU + missing manager approval (ra_sig == 0).
    if (EKU_CERT_REQUEST_AGENT in ekus or EKU_CERT_REQUEST_AGENT in app_policies) \
            and ra_sig == 0:
        findings.append(("ESC3", "HIGH",
                         ["cert-request-agent-eku", "no-manager-approval"]))

    # ESC6: subordinate-CA EKU (LDAP-observable partial signal for EDITF flag).
    # Phase 256 A-02: MEDIUM, not HIGH - a partial signal, not ESC6 itself.
    if EKU_SUBORDINATE_CA in app_policies or EKU_SUBORDINATE_CA in ekus:
        findings.append(("ESC6", "MEDIUM", ["subordinate-ca-eku"]))

    return findings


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


def _bind_and_query(
    host: str,
    port: int,
    timeout: int,
    *,
    user: "str | None" = None,
    password: "str | None" = None,
    use_ssl: bool = False,
    ca_file: "str | None" = None,
    allow_insecure_password: bool = False,
):
    """SIMPLE-or-ANONYMOUS LDAP bind. Returns (Connection, config_base_dn).
    Raises ``ldap3.core.exceptions.LDAPBindError`` on bind failure so the
    caller converts to an ADCS-UNREACH coverage gap.

    Phase 280.1: a password is sent only over TLS to a server whose certificate
    verifies, unless ``allow_insecure_password``. Otherwise
    ``LdapTransportRefused`` is raised before any connection is opened.
    """
    with_password = bool(user and password)
    if with_password and not use_ssl and not allow_insecure_password:
        raise LdapTransportRefused(
            CAUSE_INSECURE_TRANSPORT,
            "password not sent: the target does not use TLS (use ldaps://)",
        )
    tls = make_tls(
        ldap3, host, verify=with_password and not allow_insecure_password,
        ca_file=ca_file,
    ) if use_ssl else None
    # Phase 239 TRUST-02: follow no referral. ldap3 defaults to following one to any host and
    # re-binding there, and the trusted-targets gate never checked that host.
    server = ldap3.Server(
        host, port=port, get_info=ldap3.ALL, connect_timeout=timeout,
        allowed_referral_hosts=[], use_ssl=use_ssl, tls=tls,
    )
    if with_password:
        conn = ldap3.Connection(
            server, user=user, password=password,
            authentication=ldap3.SIMPLE, receive_timeout=timeout,
            auto_referrals=False,
        )
    else:
        conn = ldap3.Connection(
            server, authentication=ldap3.ANONYMOUS, receive_timeout=timeout,
            auto_referrals=False,
        )
    if not conn.bind():
        bind_exc = ldap3.core.exceptions.LDAPBindError(
            conn.last_error or "bind-rejected"
        )
        res = getattr(conn, "result", None)
        bind_exc.result_code = res.get("result") if isinstance(res, dict) else None
        raise bind_exc
    config_base = None
    info = getattr(server, "info", None)
    if info is not None:
        other = getattr(info, "other", None) or {}
        nc = other.get("configurationNamingContext")
        if nc:
            config_base = nc[0] if isinstance(nc, (list, tuple)) else nc
    return conn, config_base


# ============================================================================
# Phase 276 helpers: attribute options, the published schema, not-assessed rows
# ============================================================================

# Longest directory-chosen name (CA, template, base, result text) kept in a row.
_NAME_MAX = 128
_BASE_MAX = 300
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")

_CA_ATTRS = ("cn", "cACertificate", "certificateTemplates", "dNSHostName")
# Every attribute a template check reads. ``msPKI-Minimal-Key-Size`` and
# ``pKIKeyUsage`` are deliberately absent: no check reads them, so a schema
# without them is not a gap and asking for them only risks the whole search.
_TPL_NAME_FLAG = "msPKI-Certificate-Name-Flag"
_TPL_ENROLL_FLAG = "msPKI-Enrollment-Flag"
_TPL_POLICY = "msPKI-Certificate-Application-Policy"
_TPL_EKU = "pKIExtendedKeyUsage"
_TPL_RA_SIG = "msPKI-RA-Signature"
_TPL_READ = (_TPL_NAME_FLAG, _TPL_ENROLL_FLAG, _TPL_POLICY, _TPL_EKU, _TPL_RA_SIG)
_TPL_ATTRS = ("cn",) + _TPL_READ

_LDAP_NO_SUCH_OBJECT = 32


def _bounded(value, limit: int = _NAME_MAX) -> str:
    """A directory-chosen string made safe to store and show: control
    characters become spaces, ``|`` (the ``service_detail`` separator) becomes
    ``/``, and the length is capped. It is never used to decide a check."""
    if isinstance(value, (bytes, bytearray)):
        text = bytes(value).decode("utf-8", errors="replace")
    else:
        text = str(value)
    return _CONTROL_RE.sub(" ", text).replace("|", "/")[:limit]


def _read_attr(raw: dict, base_name: str) -> list:
    """Every value of one attribute, whatever option it came back under.

    ``cACertificate;binary`` and ``cACertificate`` are one attribute: names
    are compared by the part before the first ``;``, case-insensitively, the
    values of all matching keys are merged in order and de-duplicated, and a
    ``None`` value is empty.
    """
    wanted = base_name.lower()
    merged: list = []
    for key, values in (raw or {}).items():
        if not isinstance(key, str) or key.split(";", 1)[0].lower() != wanted:
            continue
        if values is None:
            continue
        if not isinstance(values, (list, tuple)):
            values = [values]
        for value in values:
            if value not in merged:
                merged.append(value)
    return merged


def _entry_name(raw: dict) -> str:
    """The entry's ``cn``, bounded; ``unknown`` when there is none."""
    cn = _scalar(_read_attr(raw, "cn"), "")
    return _bounded(cn) if cn else "unknown"


def _schema_attribute_types(conn):
    """The server's published attribute types, or None when it published
    none (or something that is not a mapping): then nothing is filtered."""
    server = getattr(conn, "server", None)
    schema = getattr(server, "schema", None)
    types = getattr(schema, "attribute_types", None)
    return types if isinstance(types, Mapping) else None


def _requested(wanted, attr_types) -> list:
    """The wanted attribute names the schema has (all of them with no schema)."""
    if attr_types is None:
        return list(wanted)
    return [a for a in wanted if a in attr_types]


def _template_losses(missing) -> "tuple[list, list]":
    """``(lost, partial)`` ESC checks when ``missing`` read attributes are not
    in the schema. A missing attribute reads as 0 / empty, which would let a
    check assert a weakness from nothing; the lost checks are dropped.

    ESC1 reads name flag, enrollment flag, RA signature and EKU. ESC2 reads
    the enrollment flag and the policy and EKU lists (any one arm suffices).
    ESC3 reads the RA signature and the policy and EKU lists. ESC6 reads the
    policy and EKU lists.
    """
    gone = [a.lower() for a in missing]
    name, enroll, pol, eku, ra = (a.lower() in gone for a in _TPL_READ)
    lost: list = []
    partial: list = []
    if name or enroll or ra or eku:
        lost.append("ESC1")
    if enroll and pol and eku:
        lost.append("ESC2")
    elif enroll or pol or eku:
        partial.append("ESC2")
    if ra or (pol and eku):
        lost.append("ESC3")
    elif pol or eku:
        partial.append("ESC3")
    if pol and eku:
        lost.append("ESC6")
    elif pol or eku:
        partial.append("ESC6")
    return lost, partial


def _result_failure(conn) -> "tuple[int, str, str] | None":
    """``(code, description, message)`` when the last search ended in a
    non-success LDAP result code without raising, else None. ``conn.result``
    that is not a dict with an integer ``result`` (a test double) is ignored."""
    res = getattr(conn, "result", None)
    if not isinstance(res, dict):
        return None
    code = res.get("result")
    if isinstance(code, bool) or not isinstance(code, int) or code == 0:
        return None
    return code, _bounded(res.get("description") or "", 64), \
        _bounded(res.get("message") or "", 160)


def _result_error(failure, what: str) -> str:
    code, desc, message = failure
    text = f"LDAP result {code} ({desc}) on the {what}"
    return f"{text}: {message}" if message else text


def _na_row(host, port, now, *, detail, error, data, category="exception"):
    """One LOW row for a check that gave no result, with its structured cause
    in ``adcs_scan_json`` (the contract ``scan_error_findings`` reads)."""
    return CryptoEndpoint(
        host=host,
        port=port,
        protocol="ADCS",
        service_detail=detail,
        severity="LOW",
        scan_error=error,
        scan_error_category=category,
        adcs_scan_json=json.dumps(data),
        scanned_at=now,
    )


def scan_adcs_targets(
    targets: list,
    timeout: int = 10,
    logger=None,
    session_start=None,
    *,
    search_base: "str | None" = None,
    user: "str | None" = None,
    password: "str | None" = None,
    ca_file: "str | None" = None,
    allow_insecure_password: bool = False,
    outcomes=None,
) -> list:
    """Scan LDAP targets for AD CS configuration. For each target, SIMPLE
    bind (or anonymous fallback) and page through (a) CA enumeration under
    ``CN=Enrollment Services,CN=Public Key Services,...`` then (b) template
    enumeration under ``CN=Certificate Templates,CN=Public Key Services,...``.

    Emits ``CryptoEndpoint(protocol="ADCS")`` per finding:
    - Weak CA signing alg / weak RSA key → HIGH ``weak-signing-alg``.
    - ESC1/ESC2/ESC3/ESC6 template misconfigs → HIGH (per classifier).
    - ESC4/ESC5/ESC7/ESC8 → one LOW ``coverage-gap`` per ESC class per
      target (4 per target — D-80-R8).

    ``ldaps://`` targets use TLS. A password is sent only over TLS to a server
    whose certificate verifies (system trust store or ``ca_file``), unless
    ``allow_insecure_password``; otherwise the target gets one ``all`` row with
    ``cause`` insecure-transport / certificate-not-verified / ca-file-unusable
    and no anonymous retry (Phase 280.1).

    Every check that gave no result is one LOW row whose ``adcs_scan_json``
    carries ``not_assessed`` (Phase 276 ADCS-10/11/12), never a silent gap:
    - ``all``: bind failed or no configuration naming context.
    - ``ca-enumeration`` / ``template-enumeration``: that search raised or
      ended in a non-success LDAP result code (entries already returned are
      kept). LDAP code 32 adds ``cause: container-not-found`` and ``bases``;
      when both containers are missing it is one ``all`` row.
    - ``ca-certificate`` (``ca|cn=<cn>|not-assessed``): a CA with no
      certificate value, or one that does not parse (``cause`` absent /
      unreadable / partly-unreadable); readable certificates are still assessed.
    - ``ca-attributes`` / ``template-attributes``: the server's published
      schema lacks an attribute a check reads; the row names it and the checks
      lost or only partly run. Attributes no check reads are never requested.
    The scan never raises (ADCS-04 SC#2).
    """
    log = logger or logging.getLogger(__name__)
    if not LDAP3_AVAILABLE:
        log.warning("ldap3 not installed — ADCS scanning disabled")
        return []

    now = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    results: list = []

    for target in targets:
        try:
            host, port, realm = _parse_target(target)
        except AmbiguousTargetError:
            log.warning(
                "ADCS: target %s does not read as one host and port; not probed",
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
        # Per-target user/password override (target object can carry them)
        t_user = getattr(target, "user", None) or user
        t_pass = getattr(target, "password", None) or password

        if t_user and t_pass and allow_insecure_password:
            log.warning(
                "ADCS: allow_insecure_adcs_password is on; the bind password "
                "for %s:%d is sent without a verified TLS connection",
                host, port,
            )
        try:
            conn, config_base = _bind_and_query(
                host, port, timeout, user=t_user, password=t_pass,
                use_ssl=target_uses_tls(target), ca_file=ca_file,
                allow_insecure_password=allow_insecure_password,
            )
        except TargetOutcomeContractError:
            raise
        except LdapTransportRefused as exc:
            log.warning("ADCS: %s:%d not contacted: %s", host, port, safe_str(exc))
            if outcomes is not None:
                outcomes.record(target, OUTCOME_INVALID_CONFIG, safe_str(exc),
                                row_emitted=True)
            results.append(_na_row(
                host, port, now,
                detail=f"adcs-unreachable|base={_bounded(base_dn, _BASE_MAX)}",
                error=safe_str(exc),
                data={"not_assessed": "all", "cause": exc.cause},
                category="invalid_input",
            ))
            continue
        except Exception as exc:
            log.warning("ADCS: bind failed for %s:%d: %s",
                        host, port, safe_str(exc))
            if is_certificate_failure(exc):
                why = f"password not sent: {safe_str(exc)}"
                if outcomes is not None:
                    outcomes.record(target, OUTCOME_UNEXPECTED_RESPONSE, why,
                                    row_emitted=True)
                results.append(_na_row(
                    host, port, now,
                    detail=f"adcs-unreachable|base={_bounded(base_dn, _BASE_MAX)}",
                    error=why,
                    data={"not_assessed": "all",
                          "cause": CAUSE_CERT_NOT_VERIFIED},
                ))
                continue
            if outcomes is not None:
                # _bind_and_query only binds SIMPLE when both are set.
                kind, why = _ldap_failure_outcome(
                    exc, have_creds=bool(t_user and t_pass),
                )
                outcomes.record(target, kind, why, row_emitted=True)
            results.append(_na_row(
                host, port, now,
                detail=f"adcs-unreachable|base={_bounded(base_dn, _BASE_MAX)}",
                error=safe_str(exc), data={"not_assessed": "all"},
            ))
            continue

        if not config_base:
            config_base = f"CN=Configuration,{base_dn}" if base_dn else None
        if not config_base:
            log.warning("ADCS: no configurationNamingContext for %s (no realm; pass search_base)", host)
            # 235.3 review A-WR-04: the bind succeeded, so the server answered;
            # the gap is configuration (search_base / realm), carried by the
            # in-band ``no-config-naming-context`` row below, not reachability.
            if outcomes is not None:
                outcomes.answered(target)
            results.append(_na_row(
                host, port, now, detail="adcs-unreachable|base=unknown",
                error="no-config-naming-context",
                data={"not_assessed": "all"}, category="config",
            ))
            continue

        if outcomes is not None:
            outcomes.answered(target)

        attr_types = _schema_attribute_types(conn)
        # Searches that ended in LDAP code 32 (D-31): reported together once
        # both have run, so a missing AD CS container is one row, not two.
        no_such: list = []

        # ----- Phase A — CA enumeration -----
        ca_base = f"CN=Enrollment Services,CN=Public Key Services,CN=Services,{config_base}"
        ca_failed = False
        ca_cert_gap = attr_types is not None and "cACertificate" not in attr_types
        ca_read = 0     # 276 D-40: entries assessed before the search stopped, if it did
        ca_seen = False     # any entry returned, assessed or not (276 D-44)
        try:
            ca_entries = conn.extend.standard.paged_search(
                search_base=ca_base,
                search_filter="(objectClass=pKIEnrollmentService)",
                search_scope=ldap3.SUBTREE,
                attributes=_requested(_CA_ATTRS, attr_types),
                paged_size=500,
                generator=True,
            )
            for entry in ca_entries:
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") and entry.get("type") != "searchResEntry":
                    continue
                ca_seen = True
                if ca_cert_gap:
                    continue    # one ca-attributes row below, not one per CA
                ca_read += 1
                raw = entry.get("raw_attributes") or {}
                cn = _entry_name(raw)
                ca_certs = _read_attr(raw, "cACertificate")
                readable = 0
                unreadable = 0
                for cert_bytes in ca_certs:
                    if not isinstance(cert_bytes, (bytes, bytearray)):
                        unreadable += 1
                        continue
                    try:
                        parsed = _parse_ca_cert(bytes(cert_bytes))
                    except Exception as exc:  # T-276-15: nothing escapes the loop
                        log.debug("ADCS: CA cert read failed: %s", safe_str(exc))
                        parsed = None
                    if parsed is None:
                        log.warning("ADCS: CA cert parse failed for cn=%s", cn)
                        unreadable += 1
                        continue
                    readable += 1
                    reasons = []
                    if is_weak_cipher(parsed.get("sig_hash") or ""):
                        reasons.append("weak-signing-alg")
                    key_alg = (parsed.get("key_alg") or "").upper()
                    key_bits = parsed.get("key_bits")
                    if key_alg == "RSA" and isinstance(key_bits, int) and key_bits < 2048:
                        reasons.append("weak-rsa-key")
                    if not reasons:
                        continue
                    scan_dict = dict(parsed)
                    scan_dict["reasons"] = reasons
                    scan_dict["ca_cn"] = cn
                    results.append(CryptoEndpoint(
                        host=host,
                        port=port,
                        protocol="ADCS",
                        cert_pubkey_alg=parsed["key_alg"],
                        cert_pubkey_size=parsed["key_bits"],
                        cert_sig_alg=parsed.get("sig_hash") or None,
                        service_detail=f"ca|cn={cn}|reason={reasons[0]}",
                        severity="HIGH",
                        adcs_scan_json=json.dumps(scan_dict),
                        scanned_at=now,
                    ))
                if not ca_certs:
                    cause = "absent"
                elif unreadable and readable:
                    cause = "partly-unreadable"
                elif unreadable:
                    cause = "unreadable"
                else:
                    cause = None
                if cause:
                    results.append(_na_row(
                        host, port, now, detail=f"ca|cn={cn}|not-assessed",
                        error=(f"CA certificate not assessed for {cn}: "
                               f"cause {cause}"),
                        data={"not_assessed": "ca-certificate",
                              "ca_cn": cn, "cause": cause},
                    ))
        except Exception as exc:
            ca_failed = True
            log.warning("ADCS: CA enumeration failed for %s:%d: %s",
                        host, port, safe_str(exc))
            results.append(_na_row(
                host, port, now,
                detail=f"adcs-unreachable|base={_bounded(ca_base, _BASE_MAX)}",
                error=safe_str(exc),
                data={"not_assessed": "ca-enumeration", "entries_read": ca_read},
            ))
        if not ca_failed:
            failure = _result_failure(conn)
            if failure is not None:
                ca_failed = True
                if failure[0] == _LDAP_NO_SUCH_OBJECT:
                    no_such = no_such + [("ca-enumeration", ca_base)]
                else:
                    results.append(_na_row(
                        host, port, now,
                        detail=f"adcs-unreachable|base={_bounded(ca_base, _BASE_MAX)}",
                        error=_result_error(failure, "CA search"),
                        data={"not_assessed": "ca-enumeration",
                              "result_code": failure[0],
                              "entries_read": ca_read},
                    ))
        if ca_cert_gap and (ca_seen or not ca_failed):
            results.append(_na_row(
                host, port, now, detail="adcs-schema-gap|ca",
                error=("the directory schema has no cACertificate attribute, "
                       "so no CA certificate was assessed"),
                data={"not_assessed": "ca-attributes",
                      "missing_attributes": ["cACertificate"],
                      "lost_checks": ["CA signature hash", "CA RSA key size"],
                      "partial_checks": []},
            ))

        # ----- Phase B — Template enumeration -----
        tpl_base = f"CN=Certificate Templates,CN=Public Key Services,CN=Services,{config_base}"
        tpl_failed = False
        tpl_missing = [] if attr_types is None else \
            [a for a in _TPL_READ if a not in attr_types]
        tpl_lost, tpl_partial = _template_losses(tpl_missing)
        tpl_read = 0    # 276 D-40, as ca_read
        try:
            tpl_entries = conn.extend.standard.paged_search(
                search_base=tpl_base,
                search_filter="(objectClass=pKICertificateTemplate)",
                search_scope=ldap3.SUBTREE,
                attributes=_requested(_TPL_ATTRS, attr_types),
                paged_size=500,
                generator=True,
            )
            for entry in tpl_entries:
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") and entry.get("type") != "searchResEntry":
                    continue
                tpl_read += 1
                raw = entry.get("raw_attributes") or {}
                cn = _entry_name(raw)
                canonical = {a: _read_attr(raw, a) for a in _TPL_READ}
                esc_findings = [
                    f for f in _classify_template_escs(canonical)
                    if f[0] not in tpl_lost
                ]
                for esc_id, severity, reasons in esc_findings:
                    primary = reasons[0] if reasons else esc_id.lower()
                    scan_dict = {
                        "template_cn": cn,
                        "esc": esc_id,
                        "reasons": reasons,
                    }
                    results.append(CryptoEndpoint(
                        host=host,
                        port=port,
                        protocol="ADCS",
                        service_detail=(
                            f"template|cn={cn}|{esc_id.lower()}-{primary}"
                        ),
                        severity=severity,
                        adcs_scan_json=json.dumps(scan_dict),
                        scanned_at=now,
                    ))
        except Exception as exc:
            tpl_failed = True
            log.warning("ADCS: template enumeration failed for %s:%d: %s",
                        host, port, safe_str(exc))
            results.append(_na_row(
                host, port, now,
                detail=f"adcs-unreachable|base={_bounded(tpl_base, _BASE_MAX)}",
                error=safe_str(exc),
                data={"not_assessed": "template-enumeration",
                      "entries_read": tpl_read},
            ))
        if not tpl_failed:
            failure = _result_failure(conn)
            if failure is not None:
                tpl_failed = True
                if failure[0] == _LDAP_NO_SUCH_OBJECT:
                    no_such = no_such + [("template-enumeration", tpl_base)]
                else:
                    results.append(_na_row(
                        host, port, now,
                        detail=f"adcs-unreachable|base={_bounded(tpl_base, _BASE_MAX)}",
                        error=_result_error(failure, "template search"),
                        data={"not_assessed": "template-enumeration",
                              "result_code": failure[0],
                              "entries_read": tpl_read},
                    ))
        if tpl_missing and (tpl_read or not tpl_failed):
            results.append(_na_row(
                host, port, now, detail="adcs-schema-gap|template",
                error=("the directory schema lacks template attributes a check "
                       f"reads: {', '.join(tpl_missing)}"),
                data={"not_assessed": "template-attributes",
                      "missing_attributes": list(tpl_missing),
                      "lost_checks": tpl_lost,
                      "partial_checks": tpl_partial},
            ))

        # ----- D-31: a missing container is one row, never two -----
        if no_such:
            bases = [_bounded(b, _BASE_MAX) for _a, b in no_such]
            if len(no_such) == 2:
                area = "all"
                detail_base = _bounded(
                    f"CN=Public Key Services,CN=Services,{config_base}", _BASE_MAX)
            else:
                area = no_such[0][0]
                detail_base = bases[0]
            results.append(_na_row(
                host, port, now, detail=f"adcs-unreachable|base={detail_base}",
                error=("the directory reported no such object (LDAP result 32) "
                       f"at {' and '.join(bases)}"),
                data={"not_assessed": area, "cause": "container-not-found",
                      "bases": bases},
            ))

        # ----- Phase C — Coverage-gap emissions (D-80-R8) -----
        # One LOW finding per non-LDAP-observable ESC class per target.
        for esc_class in _COVERAGE_GAP_ESCS:
            results.append(CryptoEndpoint(
                host=host,
                port=port,
                protocol="ADCS",
                service_detail=(
                    f"coverage-gap|{esc_class}|reason=not-ldap-observable"
                ),
                severity="LOW",
                adcs_scan_json=json.dumps({
                    "esc": esc_class,
                    "reason": "not-ldap-observable",
                }),
                scanned_at=now,
            ))

        # Defensive unbind — never let cleanup raise.
        try:
            conn.unbind()
        except Exception:
            pass

    return results
