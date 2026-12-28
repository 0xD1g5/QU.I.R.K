"""Centralized weak-crypto predicates — Phase 73 / INTEL-02.

Decision enforcement:
  - D-02: Single source of truth for weak-cipher token detection across the
    intelligence/evidence subsystem (email/broker/SAML predicates route here).
  - D-02a: Token set is module-private (_WEAK_CIPHER_TOKENS); helpers are
    public — discourages bypass.
  - D-10: Legacy-TLS-version detection (is_legacy_tls_version) co-locates
    here; deferred standalone tls_versions.py module per CONTEXT Deferred
    Ideas.
  - RESEARCH C-8: _WEAK_CIPHER_TOKENS includes "CBC3" for parity with
    quirk/scanner/tls_capabilities.py:103 weak_markers tuple.

Public surface:
  is_weak_cipher(cipher_or_label: str | None) -> bool
  is_legacy_tls_version(tls_version: str | None) -> bool
  is_pfs_cipher(cipher: str | None) -> bool                    # Phase 77 D-05
  is_weak_cipher_classification(cipher: str | None) -> bool   # Phase 77 D-05
  has_legacy_tls_versions_signal(tls_version, tls_supported_versions) -> bool  # Phase 211-03
  is_max_legacy_tls(tls_version, tls_supported_versions) -> bool  # Phase 236 D-01
  is_weak_signature_hash(name: str | None) -> bool             # Phase 238 D-17
  is_rsa_key_alg(alg: str | None) -> bool                      # Phase 277 D-13
  is_undersized_rsa(alg: str | None, size) -> bool             # Phase 238 D-20
  kerberos_weak_etype(service_detail: str | None) -> tuple | None  # Phase 256 A-01/A-04
  is_weak_bearer_alg(alg: str | None) -> bool                  # Phase 257 SCORE-16 D-16
  is_weak_broker_cipher(cipher: str | None) -> bool            # Phase 277 review D-36 (narrow; removed in Phase 278 plan 05 task 3)
  is_weak_tls_suite(cipher: str | None) -> bool                # Phase 278 D-35 (the one predicate)
  weak_tls_suite_kinds(cipher: str | None) -> frozenset[str]   # Phase 278 D-35
"""
from __future__ import annotations

from typing import Final

# D-02 base token set + CBC3 (RESEARCH C-8 parity with tls_capabilities.py:103).
_WEAK_CIPHER_TOKENS: Final[frozenset[str]] = frozenset({
    "DES", "3DES", "CBC3", "RC4", "MD5", "NULL", "EXPORT", "ANON",
    "DES-CBC", "IDEA",
    # SAML SHA-1 family (D-02)
    "SHA1", "SHA-1",
})

# D-10 legacy TLS versions (sourced from evidence.py motion_broker inline set).
_LEGACY_TLS_VERSIONS: Final[frozenset[str]] = frozenset({
    "TLSV1", "TLSV1.0", "TLSV1.1", "SSLV3",
})


def is_weak_cipher(cipher_or_label: str | None) -> bool:
    """Return True if any weak-crypto token is present (D-02).

    Uppercases the input once, then checks substring membership of every
    token in _WEAK_CIPHER_TOKENS. Returns False on None/empty.
    """
    if not cipher_or_label:
        return False
    upper = cipher_or_label.upper()
    return any(token in upper for token in _WEAK_CIPHER_TOKENS)


def is_legacy_tls_version(tls_version: str | None) -> bool:
    """Return True if *tls_version* names a legacy TLS/SSL version (D-10).

    Uppercases the input once, then checks exact membership against
    _LEGACY_TLS_VERSIONS. Returns False on None/empty.
    """
    if not tls_version:
        return False
    return tls_version.upper() in _LEGACY_TLS_VERSIONS


# Phase 77 D-05 — closes scanners-protocol/IN-05: centralize the local
# `_is_pfs` / `_is_weak` inner functions previously duplicated across
# broker_scanner.py, email_scanner.py, and tls_scanner.py.
# Mirror of the 6-token weak-cipher set used by the 3 scanners pre-Phase 77.
# Kept separate from _WEAK_CIPHER_TOKENS above (which serves a broader
# classification used by the intelligence layer — different semantics).
_WEAK_CLASSIFICATION_TOKENS: Final[tuple[str, ...]] = (
    "RC4", "3DES", "CBC3", "NULL", "EXPORT", "MD5",
)


def is_pfs_cipher(cipher: str | None) -> bool:
    """Return True iff *cipher* provides Perfect Forward Secrecy (Phase 77 D-05).

    Consolidates the local ``_is_pfs`` from ``broker_scanner.py``,
    ``email_scanner.py``, and ``tls_scanner.py``. Matches both the OpenSSL
    short-name form (``ECDHE-RSA-AES128-GCM-SHA256``) and the IANA
    ``TLS_ECDHE_*`` form by checking either ``ECDHE`` or ``DHE`` token
    presence after uppercasing — same semantics as the deleted callers.
    """
    if not cipher:
        return False
    upper = cipher.upper()
    return "ECDHE" in upper or "DHE" in upper


def has_legacy_tls_versions_signal(
    tls_version: str | None, tls_supported_versions: str | None
) -> bool:
    """Return True iff *tls_version* or *tls_supported_versions* signals a
    legacy TLS 1.0/1.1 endpoint (Phase 211-03 / DENOM-04 leg 2).

    Extracted from `quirk.engine.findings_evaluator._has_legacy_tls_versions`,
    which now delegates here as a thin wrapper, so `evidence.py`'s
    endpoint-derived `legacy_tls_count` counter cannot drift from the CLI
    finding generator's own predicate -- the exact drift class that produced
    the Modern TLS leg of the 17-vs-18 headline-score divergence (a
    LOW-severity finding-count proxy that was structurally 0 on the
    dashboard pipeline, which emits no LOW severity at all).

    Case-SENSITIVE membership against exactly {"TLSv1", "TLSv1.1"} — this is
    intentionally NARROWER than :func:`is_legacy_tls_version` above (which is
    case-insensitive and also matches "TLSv1.0"/"SSLv3"). That function
    serves a different audience (the motion broker/email weak-TLS counters)
    and must not be conflated with this one; mirror
    `_has_legacy_tls_versions`'s exact historical behaviour instead.
    """
    ver = (tls_version or "").strip()
    if ver in {"TLSv1", "TLSv1.1"}:
        return True

    supported = (tls_supported_versions or "").strip()
    if not supported:
        return False
    versions = {v.strip() for v in supported.split(",") if v.strip()}
    return bool({"TLSv1", "TLSv1.1"} & versions)


_MODERN_TLS_VERSIONS: Final[frozenset[str]] = frozenset({"TLSv1.2", "TLSv1.3"})
_MAX_LEGACY_VERSIONS: Final[frozenset[str]] = frozenset(
    {"SSLv2", "SSLv3", "TLSv1", "TLSv1.1"}
)


# Phase 255 D-21: ascending protocol order used to infer the highest offered
# version when the negotiated one is missing. Only exact members are ranked;
# any other string is ignored (T-255-21), never raised on.
_TLS_VERSION_ORDER: Final[tuple[str, ...]] = (
    "SSLv2",
    "SSLv3",
    "TLSv1",
    "TLSv1.1",
    "TLSv1.2",
    "TLSv1.3",
)


def max_legacy_version(
    tls_version: str | None, tls_supported_versions: str | None
) -> str | None:
    """Return the endpoint's highest version when it is legacy and no TLS 1.2+
    is offered, else ``None`` (Phase 255 D-21).

    The version is the stripped *tls_version*; when that is empty or not a
    member of ``_TLS_VERSION_ORDER`` it is inferred as the highest entry of
    *tls_supported_versions* by
    ``_TLS_VERSION_ORDER`` (unknown strings ignored). A TLS 1.2/1.3 entry in
    the supported list always wins (returns ``None``), as in
    :func:`is_max_legacy_tls`. Callers that need a printable version (the
    dashboard HIGH title) use this so they never render "None".
    """
    supported = (tls_supported_versions or "").strip()
    versions = {v.strip() for v in supported.split(",") if v.strip()}
    if _MODERN_TLS_VERSIONS & versions:
        return None
    ver = (tls_version or "").strip()
    # Code review IN-05: an unrecognised negotiated version (e.g. "TLSv1.0")
    # is treated like an empty one, so the supported list still drives the
    # inference instead of suppressing it.
    if ver not in _TLS_VERSION_ORDER:
        ranked = [v for v in _TLS_VERSION_ORDER if v in versions]
        ver = ranked[-1] if ranked else ""
    return ver if ver in _MAX_LEGACY_VERSIONS else None


def is_max_legacy_tls(
    tls_version: str | None, tls_supported_versions: str | None
) -> bool:
    """Return True iff the endpoint's HIGHEST version is legacy and no TLS 1.2+
    is offered (Phase 236 D-01 / D-20).

    This is the HIGH tier of the two-tier legacy-TLS rule shared by the report
    and the dashboard; :func:`has_legacy_tls_versions_signal` minus this is the
    LOW tier (legacy offered alongside TLS 1.2+), so the tiers never overlap.

    Two deliberate choices, mirroring the sibling's case-sensitive style:

    * The maximum set includes SSLv2/SSLv3 (D-20). An SSL-only server is worse
      than a TLS 1.0 one, but ``has_legacy_tls_versions_signal`` is False for
      it, so this predicate must NOT gate on that signal first.
    * A TLS 1.2/1.3 entry in ``tls_supported_versions`` wins even when
      ``tls_version`` itself reads legacy (inconsistent scanner data is
      treated as modern-capable, never as a false HIGH).

    Phase 255 D-21: an empty ``tls_version`` is inferred as the highest entry
    of ``tls_supported_versions`` (see :func:`max_legacy_version`), so a
    legacy-only list is HIGH even when the negotiated version is missing.
    """
    return max_legacy_version(tls_version, tls_supported_versions) is not None


def has_any_legacy_tls(
    tls_version: str | None, tls_supported_versions: str | None
) -> bool:
    """Return True iff the endpoint offers any legacy version, either tier
    (Phase 255 D-22).

    One audience: ``evidence.build_evidence_summary``'s ``legacy_tls_count``
    counter, which must count every row the findings rate legacy (LOW or HIGH
    tier), including SSL-only servers. Without the HIGH-tier leg an SSLv3-only
    endpoint was not counted and outscored a TLS 1.0-only one.

    :func:`has_legacy_tls_versions_signal` is deliberately not widened to do
    this: it is the LOW-tier predicate the findings share, and its docstring
    pins its exact historical TLS 1.0/1.1 behaviour. Composing the two shared
    predicates here keeps the counter tied to the findings (Phase 211-03).
    """
    return has_legacy_tls_versions_signal(
        tls_version, tls_supported_versions
    ) or is_max_legacy_tls(tls_version, tls_supported_versions)


def is_weak_cipher_classification(cipher: str | None) -> bool:
    """Return True iff *cipher* is weak by classification (Phase 77 D-05).

    Consolidates the local ``_is_weak`` from ``broker_scanner.py``,
    ``email_scanner.py``, and ``tls_scanner.py``. The 6-token set
    (RC4 / 3DES / CBC3 / NULL / EXPORT / MD5) preserves the exact
    semantics of the three deleted inner functions.

    NOTE: This is intentionally narrower than :func:`is_weak_cipher` (which
    serves the intelligence-layer SAML/SHA1/IDEA/DES surface). Callers must
    not collapse the two — they have different audiences.
    """
    if not cipher:
        return False
    upper = cipher.upper()
    return any(token in upper for token in _WEAK_CLASSIFICATION_TOKENS)


def is_weak_broker_cipher(cipher: str | None) -> bool:
    """The broker "Weak cipher suite" HIGH predicate (non-PFS RSA key
    exchange, 3DES, RC4, weak CBC).

    Phase 277 review D-36: lives here so the broker scanner can judge every suite
    sslyze enumerated with the very predicate the finding evaluator applies to the
    stored suite (``quirk.engine.findings_evaluator`` re-exports it; the evaluator
    imports the scanner's helpers, so the scanner cannot import the evaluator).
    Shared with run_scan's row merge so the kept row carries a suite this
    predicate would flag.
    """
    c = (cipher or "").upper()
    return (
        c.startswith("TLS_RSA_WITH_")
        or any(s in c for s in ("AES128-SHA", "AES256-SHA", "3DES", "RC4", "DES-CBC"))
    ) and "ECDHE" not in c and "DHE" not in c


def is_weak_tls_suite(cipher: str | None) -> bool:
    """The one weak TLS suite predicate (Phase 278 D-35): broker finding, broker counter, closure
    and the suite check of an enumeration all use it; email follows in plan 06.

    It is the rule the broker counter applied until Phase 278 (``TLS_RSA_WITH_`` prefix, or a
    token of :func:`is_weak_cipher`, or AES128-SHA / AES256-SHA without DHE or ECDHE), moved here
    unchanged under a neutral name. Over sslyze's IANA names it flags everything the narrower
    broker finding rule (:func:`is_weak_broker_cipher`) and the email finding flag, plus NULL,
    anonymous, EXPORT, DES, 3DES, RC4, RC2, IDEA and MD5 suites that used to cost points with no
    finding. ECDHE and DHE suites with AES-CBC stay unflagged. It does not flag OpenSSL-style
    names of an RSA key exchange GCM suite (``AES128-GCM-SHA256``) nor ``ADH-...-GCM`` names,
    as before; do not widen it here (ledger candidate).
    """
    c = str(cipher or "").upper()
    return bool(c) and (
        c.startswith("TLS_RSA_WITH_")
        or is_weak_cipher(c)
        or (any(s in c for s in ("AES128-SHA", "AES256-SHA"))
            and "ECDHE" not in c and "DHE" not in c)
    )


# The kinds of a flagged suite (Phase 278 D-35), for finding texts that must be true for the
# suite found and never claim, say, RSA key exchange for an ECDHE suite.
WEAK_KIND_NO_ENCRYPTION: Final[str] = "no_encryption"
WEAK_KIND_NO_AUTHENTICATION: Final[str] = "no_authentication"
WEAK_KIND_EXPORT: Final[str] = "export"
WEAK_KIND_BROKEN_CIPHER: Final[str] = "broken_cipher"
WEAK_KIND_NO_FORWARD_SECRECY: Final[str] = "no_forward_secrecy"
WEAK_KIND_ORDER: Final[tuple[str, ...]] = (
    WEAK_KIND_NO_ENCRYPTION, WEAK_KIND_NO_AUTHENTICATION, WEAK_KIND_EXPORT,
    WEAK_KIND_BROKEN_CIPHER, WEAK_KIND_NO_FORWARD_SECRECY,
)
_BROKEN_TOKENS: Final[frozenset[str]] = frozenset(
    {"DES", "DES40", "3DES", "CBC3", "RC4", "RC2", "IDEA", "MD5", "SHA1"}
)
# First token of an OpenSSL-style name that is NOT a static RSA key exchange.
_NON_RSA_KX_FIRST: Final[frozenset[str]] = frozenset(
    {"ECDHE", "DHE", "EDH", "ADH", "AECDH", "ECDH", "DH", "PSK", "SRP", "KRB5", "GOST", "ECDHE-PSK"}
)
_MAX_KIND_INPUT: Final[int] = 256


def _suite_tokens(cipher: str | None) -> list[str]:
    """Upper-cased name split at ``_`` and ``-`` (input cut at 256 characters first: linear, bounded)."""
    return str(cipher or "")[:_MAX_KIND_INPUT].upper().replace("-", "_").split("_")


def _static_key_exchange(name_upper: str, tokens: list[str]) -> str | None:
    """``"rsa"`` for a static RSA key exchange, ``"dh"`` for a static (EC)DH one, else None.

    Both give no forward secrecy. IANA names carry it in the second token (``TLS_RSA_WITH_``,
    ``TLS_DH_RSA_WITH_``, ``TLS_ECDH_ECDSA_WITH_``); an OpenSSL-style name carries it in the
    first (after an ``EXP-`` prefix): no prefix at all is static RSA (``AES128-SHA``,
    ``DES-CBC3-SHA``); ``DH-`` and ``ECDH-`` are static DH; ECDHE, DHE, EDH, ADH, AECDH, PSK, SRP
    and KRB5 are neither.
    """
    if name_upper.startswith(("TLS_", "SSL_")):
        second = tokens[1] if len(tokens) > 1 else ""
        if second in ("RSA", "CK"):
            return "rsa"
        return "dh" if second in ("DH", "ECDH") else None
    parts = name_upper.split("-")
    if parts and (parts[0] in ("EXP", "EXP1024") or parts[0].startswith("EXPORT")):
        parts = parts[1:]
    if not parts:
        return None
    if parts[0] in ("DH", "ECDH"):
        return "dh"
    return None if parts[0] in _NON_RSA_KX_FIRST else "rsa"


def is_rsa_key_exchange_suite(cipher: str | None) -> bool:
    """True when the suite uses a static RSA key exchange (``TLS_RSA_*`` or an OpenSSL name such as
    ``AES128-SHA``): no forward secrecy, and quantum-vulnerable. False for ECDHE, DHE, anonymous
    and static (EC)DH suites."""
    upper = str(cipher or "")[:_MAX_KIND_INPUT].upper()
    tokens = _suite_tokens(cipher)
    if {"ANON", "ADH", "AECDH"} & set(tokens):
        return False
    return _static_key_exchange(upper, tokens) == "rsa"


def weak_tls_suite_kinds(cipher: str | None) -> frozenset[str]:
    """The kinds of weakness of a suite :func:`is_weak_tls_suite` flags, empty for any other name.

    ``no_encryption`` (NULL), ``no_authentication`` (anonymous: ``anon``, ADH, AECDH), ``export``
    (export-grade), ``broken_cipher`` (DES, 3DES, RC4, RC2, IDEA, MD5, SHA-1) and
    ``no_forward_secrecy`` (a static key exchange: RSA, ``TLS_RSA_*`` or an OpenSSL name with no
    prefix such as ``AES128-SHA``, or static DH/ECDH; :func:`is_rsa_key_exchange_suite` tells
    RSA apart). One suite can have several kinds; an ECDHE, DHE or anonymous suite never has
    ``no_forward_secrecy``.
    """
    if not is_weak_tls_suite(cipher):
        return frozenset()
    upper = str(cipher or "")[:_MAX_KIND_INPUT].upper()
    tokens = _suite_tokens(cipher)
    kinds: set[str] = set()
    if "NULL" in tokens:
        kinds.add(WEAK_KIND_NO_ENCRYPTION)
    if {"ANON", "ADH", "AECDH"} & set(tokens):
        kinds.add(WEAK_KIND_NO_AUTHENTICATION)
    if any(t == "EXP" or t.startswith("EXPORT") or t.startswith("EXP1024") for t in tokens):
        kinds.add(WEAK_KIND_EXPORT)
    if _BROKEN_TOKENS & set(tokens) or "SHA_1" in upper.replace("-", "_"):
        kinds.add(WEAK_KIND_BROKEN_CIPHER)
    if WEAK_KIND_NO_AUTHENTICATION not in kinds and _static_key_exchange(upper, tokens):
        kinds.add(WEAK_KIND_NO_FORWARD_SECRECY)
    return frozenset(kinds)


def weak_tls_suite_algorithms(cipher: str | None) -> tuple[str, ...]:
    """The broken algorithms (DES, 3DES, RC4, RC2, IDEA, MD5, SHA-1) a flagged suite names, in a
    fixed order, for texts that say which ones were found."""
    tokens = set(_suite_tokens(cipher))
    found = []
    if "3DES" in tokens or "CBC3" in tokens:
        found.append("3DES")
    if ("DES" in tokens or "DES40" in tokens) and "3DES" not in tokens and "CBC3" not in tokens:
        found.append("DES")
    for name in ("RC4", "RC2", "IDEA", "MD5"):
        if name in tokens:
            found.append(name)
    if "SHA1" in tokens:
        found.append("SHA-1")
    return tuple(found)


_WEAK_SIGNATURE_HASHES: Final[frozenset[str]] = frozenset(
    {"sha1", "md5", "md4", "md2"}
)


def is_weak_signature_hash(name: str | None) -> bool:
    """Return True iff *name* is a weak certificate signature hash (Phase 238 D-17).

    Exact membership after ``.strip().lower()`` against sha1 / md5 / md4 /
    md2 -- the short hash-name shape the TLS scanner stores in
    ``cert_sig_alg``. ``None``, empty and ``"unknown"`` are never weak, and
    there is no substring match: the OID-name shape some scanners store
    (``sha1WithRSAEncryption``, email/broker) is deliberately NOT matched and
    is deferred. Do not reuse :func:`is_weak_cipher` for this; it is a
    substring cipher-token check with a different audience.
    """
    if not name:
        return False
    return name.strip().lower() in _WEAK_SIGNATURE_HASHES


_RSA_FAMILY: Final[frozenset[str]] = frozenset({"RSA", "RSA-PSS"})


def is_rsa_key_alg(alg: str | None) -> bool:
    """Return True iff *alg* names an RSA certificate key: ``RSA`` or ``RSA-PSS``
    (Phase 277 D-13).

    The one predicate for every rule that asks "is this an RSA key" of a
    certificate key name. The TLS, email and broker scanners store ``RSA-PSS``
    when the certificate's key is id-RSASSA-PSS, and every such rule must treat
    it as RSA, or relabelling the key silently drops findings. Case-insensitive
    and whitespace-tolerant, like :func:`is_undersized_rsa`; ``None`` and the
    empty string are False. Not a prefix match: ``RSASHA256`` (a DNSSEC
    algorithm) and ``RS256`` (a JWT algorithm) are not certificate keys.
    """
    return (alg or "").strip().upper() in _RSA_FAMILY


def is_undersized_rsa(alg: str | None, size) -> bool:
    """Return True iff *alg* is RSA / RSA-PSS with a key below 2048 bits
    (Phase 238 D-20).

    One predicate shared by the report and the dashboard so the two surfaces
    cannot disagree on an undersized RSA key. *size* must be an ``int`` (a
    ``bool`` is rejected) with ``0 < size < 2048``: a size of 0 is an
    undetermined value, not a 0-bit key, and never counts as undersized.
    """
    if not is_rsa_key_alg(alg):
        return False
    if not isinstance(size, int) or isinstance(size, bool):
        return False
    return 0 < size < 2048


def is_undersized_ecdsa(alg: str | None, size) -> bool:
    """Return True iff *alg* is ECDSA with a key below 256 bits (the P-256
    classical minimum; 256 review WR-06).

    One predicate for the report, the dashboard and
    :func:`is_quantum_vulnerable_cert_key`, as :func:`is_undersized_rsa` is for
    RSA. *size* must be an ``int`` (a ``bool`` is rejected) with
    ``0 < size < 256``: a size of 0 is an undetermined value, not a 0-bit key.
    Only the ``ECDSA`` label qualifies; ``EC`` is not folded in here (review
    IN-01, deferred: it would add a HIGH no TLS writer produces today).
    """
    if (alg or "").strip().upper() != "ECDSA":
        return False
    if not isinstance(size, int) or isinstance(size, bool):
        return False
    return 0 < size < 256


_EC_FAMILY: Final[frozenset[str]] = frozenset({"ECDSA", "EC"})


def is_weak_saml_key(alg: str | None, size) -> bool:
    """Return True iff a SAML certificate key is undersized for its family
    (Phase 255 CLASS-02, D-06).

    RSA / RSA-PSS keys are weak below 2048 bits (via
    :func:`is_undersized_rsa`); ECDSA / EC keys are weak below 256 bits (the
    same P-256 floor the TLS undersized-ECDSA check uses). Every other
    algorithm (Ed25519, Ed448, UNKNOWN, ``None``) returns False. Shared by
    ``findings_evaluator.evaluate_identity_endpoints`` (the finding) and
    ``evidence.build_evidence_summary`` (``saml_weak_signing_count``, the
    score penalty) so a key cannot gain or lose one without the other. *size*
    must be an ``int`` (a ``bool`` is rejected) greater than 0.
    """
    family = (alg or "").strip().upper()
    if is_rsa_key_alg(family):
        return is_undersized_rsa(family, size)
    if family not in _EC_FAMILY:
        return False
    if not isinstance(size, int) or isinstance(size, bool):
        return False
    return 0 < size < 256


def is_quantum_vulnerable_cert_key(alg: str | None, size) -> bool:
    """Return True iff a TLS certificate key earns the quantum-vulnerable MEDIUM
    (Phase 256 D-14).

    One predicate for the report and the dashboard. The decision is the
    classifier's: ``classify_algorithm(alg)`` must resolve to NIST quantum
    level 0 (RSA, RSA-PSS, ECDSA, EC, Ed25519, Ed448, DSA). DH, unknown names
    (classifier ``None``) and the PQC families (levels 1/3/5) never qualify.
    RSA-PSS qualifies since Phase 277 D-13: the scanners now name an
    id-RSASSA-PSS key ``RSA-PSS``, and it must raise the same finding as an RSA
    key of that size (the classifier has an ``rsa-pss`` row).
    A row that already carries the undersized-RSA or undersized-ECDSA HIGH
    (:func:`is_undersized_ecdsa`) is excluded so one key yields one finding;
    a key of unknown size (0) is not undersized and keeps the MEDIUM.

    The classifier is imported lazily: ``quirk.cbom.classifier`` pulls in
    cyclonedx, which this leaf util module must not require at import time.
    """
    name = (alg or "").strip()
    if not name:
        return False
    if is_undersized_rsa(name, size) or is_undersized_ecdsa(name, size):
        return False
    from quirk.cbom.classifier import classify_algorithm

    return classify_algorithm(name)[1] == 0


def is_weak_bearer_alg(alg: str | None) -> bool:
    """Return True iff a bearer token's declared algorithm counts as weak
    (Phase 257 SCORE-16 D-16).

    One predicate for ``bearer_token_weak_alg_count``. Empty and ``none`` (any
    case) are never counted: the unsigned-token CRITICAL owns them (Phase 230
    D-15, no double count), and they are checked first because
    ``classify_algorithm("none")`` reports level 0. Otherwise the decision is
    the classifier's: level 0 (RS256, PS256, ES256, EdDSA, HS256 ...) is weak,
    level >= 1 (ML-DSA, SLH-DSA) is not, and an unclassified name (``None``,
    e.g. ``MLDSA65`` or a typo) is weak, because an unrecognised algorithm is
    never assumed quantum-safe. HS* stays weak because the classifier rates
    HMAC level 0; that policy is the classifier's (D-17, ledger row
    261206-classifier-symmetric-hash-level-inconsistencies), not this
    predicate's.

    The classifier is imported lazily: ``quirk.cbom.classifier`` pulls in
    cyclonedx, which this leaf util module must not require at import time.
    """
    name = (alg or "").strip()
    if not name or name.lower() == "none":
        return False
    from quirk.cbom.classifier import classify_algorithm

    level = classify_algorithm(name)[1]
    return level is None or level == 0


def kerberos_weak_etype(service_detail: str | None) -> tuple[str, str, str] | None:
    """Return (etype_id, name, severity) for a weak Kerberos etype row, else None.

    Phase 256 A-01 / A-04. Parses ``etype:{id}:{name}:{token}``. Only DES
    (ids 1/2/3, ``des*``) -> CRITICAL and RC4 (id 23, ``rc4*``) -> HIGH are
    weak. Every AES etype (17-20, ``aes*``) is never weak. The stored token
    severity is ignored, so stored rows re-derive under the current rule.
    Anything malformed or unknown -> None.
    """
    if not service_detail:
        return None
    parts = str(service_detail).split(":")
    if len(parts) < 4 or parts[0] != "etype":
        return None
    etype_id = parts[1].strip()
    name = parts[2].strip().lower()
    if name.startswith("aes") or etype_id in {"17", "18", "19", "20"}:
        return None
    if etype_id in {"1", "2", "3"} or name.startswith("des"):
        return (etype_id, parts[2].strip(), "CRITICAL")
    if etype_id == "23" or name.startswith("rc4"):
        return (etype_id, parts[2].strip(), "HIGH")
    return None
