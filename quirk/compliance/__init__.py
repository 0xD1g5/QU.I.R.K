"""Phase 49 D-01: Compliance mapping for QUIRK findings (PCI-DSS 4.0.1, HIPAA 45 CFR, FIPS 140-3).

Maintenance cadence: see docs/operators-guide.md §"Compliance Map Maintenance".

Compliance refs are EAGERLY attached to every finding dict by
quirk.engine.findings_evaluator._build_finding (Phase 49 D-02; hosted in
the engine module that superseded the original Phase 49 host in Phase 72).
Renderers and JSON exports consume the `compliance` field as already-
attached data — DO NOT import COMPLIANCE_MAP into renderer code.

Title normalization (Pitfall 1): COMPLIANCE_MAP keys are the LITERAL title
strings emitted by the finding-producing sites (quirk/engine/
findings_evaluator.py and quirk/dashboard/api/routes/scan.py; the module
hosting these sites was renamed away from its Phase 49 name in Phase 72),
parens preserved. The 7 f-string titles whose runtime form contains an
interpolated value go through TITLE_PREFIX_ALIASES: a literal source-text
prefix maps to a canonical COMPLIANCE_MAP (or UNMAPPED_TITLES) key. See
normalize_finding_title in this module (Phase 178 IDENT-01 — the prior
private compliance-only normalizer implementation formerly in
quirk/engine/findings_evaluator.py was collapsed into this single public
function).
"""
from __future__ import annotations

import datetime
import logging
import sys
from typing import Any, Dict, FrozenSet, List

from quirk.util.staleness import resolve_today

logger = logging.getLogger(__name__)

# Phase 49 D-04 / COMPLY-08: configurable freshness threshold.
STALENESS_THRESHOLD_DAYS: int = 365

# Stable ISO date used as the initial last_verified for every Phase 49 entry.
# Bump per-entry on re-verification, not on cosmetic edits.
_PHASE_49_VERIFIED: str = "2026-05-05"

# Source URL anchors (lifted to module-level constants so refactors stay one-touch).
_PCI_4_0_1_URL = (
    "https://docs-prv.pcisecuritystandards.org/PCI%20DSS/Standard/PCI-DSS-v4_0_1.pdf"
)
_HIPAA_164_312_URL = (
    "https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/"
    "subpart-C/section-164.312"
)
_FIPS_140_3_URL = "https://csrc.nist.gov/pubs/fips/140-3/final"

# Phase 52 — SOC2 + ISO 27001:2022 framework constants (D-05, D-07)
_PHASE_52_VERIFIED: str = "2026-05-05"
_SOC2_CC_URL = "https://www.aicpa-cima.com/topic/audit-assurance/audit-and-assurance-greater/trust-services-criteria"
_ISO_27001_URL = "https://www.iso.org/standard/82875.html"


def _pci(control: str) -> Dict[str, Any]:
    return {
        "framework": "PCI-DSS 4.0.1",
        "control": control,
        "version": "4.0.1",
        "last_verified": _PHASE_49_VERIFIED,
        "source_url": _PCI_4_0_1_URL,
    }


def _hipaa(control: str) -> Dict[str, Any]:
    return {
        "framework": "HIPAA 45 CFR",
        "control": control,
        "version": "2024-rev",
        "last_verified": _PHASE_49_VERIFIED,
        "source_url": _HIPAA_164_312_URL,
    }


def _fips(control: str) -> Dict[str, Any]:
    return {
        "framework": "FIPS 140-3",
        "control": control,
        "version": "FIPS 140-3",
        "last_verified": _PHASE_49_VERIFIED,
        "source_url": _FIPS_140_3_URL,
    }


def _soc2(control: str) -> Dict[str, Any]:
    """SOC2 Trust Services Criteria 2017 revision builder (Phase 52 D-05)."""
    return {
        "framework": "SOC2 CC",
        "control": control,
        "version": "2017-rev",
        "last_verified": _PHASE_52_VERIFIED,
        "source_url": _SOC2_CC_URL,
    }


def _iso(control: str) -> Dict[str, Any]:
    """ISO 27001:2022 builder. Use 8.x clause numbering only (Phase 52 D-07)."""
    return {
        "framework": "ISO 27001:2022",
        "control": control,
        "version": "ISO 27001:2022",
        "last_verified": _PHASE_52_VERIFIED,
        "source_url": _ISO_27001_URL,
    }


# Phase 49 Pitfall 1: f-string titles whose runtime form contains an
# interpolated value. Each key is a LITERAL source-text PREFIX from
# the title-emission site (quirk/engine/findings_evaluator.py); the value
# is the canonical key in COMPLIANCE_MAP (or
# UNMAPPED_TITLES) the runtime title resolves to.
#
# normalize_finding_title applies LONGEST-PREFIX-FIRST matching, so
# "Severely outdated Python cryptography package (" wins over any shorter
# overlap. Order in this dict is informational only.
TITLE_PREFIX_ALIASES: Dict[str, str] = {
    # Phase 277 D-06: plaintext Redis that answered -NOAUTH, -DENIED, or whose
    # reply was not recorded reads "Plaintext Redis listener"; it is the same
    # item as the "(no auth)" title (compliance, remediation, ticket and
    # closure identity). The old title also starts with this prefix and maps to
    # itself, so no stored fingerprint moves.
    "Plaintext Redis listener": "Plaintext Redis listener (no auth)",
    # line 90 — interpolated label sits mid-string, no parens.
    "End-of-life ": "End-of-life in container image",
    # line 105 — interpolated (name@version) at end-paren.
    "Container image uses quantum-vulnerable crypto library (":
        "Container image uses quantum-vulnerable crypto library",
    # line 127
    "Severely outdated Python cryptography package (":
        "Severely outdated Python cryptography package in container image",
    # line 143
    "Outdated Python cryptography package (":
        "Outdated Python cryptography package in container image",
    # line 161
    "Outdated pyOpenSSL package (":
        "Outdated pyOpenSSL package in container image",
    # line 178
    "Outdated libgcrypt (":
        "Outdated libgcrypt in container image",
    # line 190 — interpolated (name@version) at end-paren; mapped to UNMAPPED.
    "Container image contains crypto library (":
        "Container image contains crypto library",
    # Phase 236 D-21: the HIGH legacy-TLS report title keeps the remediation /
    # ticket fingerprint of the LOW title it replaces for max-legacy endpoints.
    # D-01 guarantees one endpoint never carries both tiers (if/elif), so this
    # alias cannot merge two findings on one host:port.
    "Only legacy TLS versions offered (no TLS 1.2+)":
        "Legacy TLS versions allowed (TLS 1.0/1.1)",
    # Phase 243 GUIDE-02 (D-05a): interpolated crypto titles. Each prefix is
    # also in _IDENTITY_BEARING_PREFIXES so ticket fingerprints keep the
    # interpolated certificate / algorithm / key segment.
    # findings_evaluator.py:1283
    "Code-signing certificate expired: ":
        "Code-signing certificate expired",
    # findings_evaluator.py:1302
    "Code-signing certificate expiring within 90 days: ":
        "Code-signing certificate expiring within 90 days",
    # findings_evaluator.py:1337
    "Code-signing certificate uses weak algorithm: ":
        "Code-signing certificate uses weak algorithm",
    # findings_evaluator.py:1573
    "OIDC RS-family algorithm: ":
        "OIDC RS-family algorithm",
    # findings_evaluator.py:1631 / :1648 — 243-REVIEW WR-02: only RSA-keyed
    # titles reach the mapped canonical keys. The weak-certificate branch
    # fires on size < 2048 for EVERY algorithm, so an ECDSA P-256 IdP
    # certificate is a known false positive (LEDGER
    # 261201-saml-p256-certificate-reported-weak-critical). Every other key
    # type falls through to the shorter prefix and an UNMAPPED_TITLES key, so
    # it attaches no compliance controls until the evaluator judges EC keys by
    # curve size. Longest-prefix-first matching makes the RSA entry win.
    "Weak SAML encryption certificate: RSA-":
        "Weak SAML encryption certificate",
    "Weak SAML signing certificate: RSA-":
        "Weak SAML signing certificate",
    "Weak SAML encryption certificate: ":
        "Weak SAML encryption certificate (non-RSA key)",
    "Weak SAML signing certificate: ":
        "Weak SAML signing certificate (non-RSA key)",
}


def normalize_finding_title(
    title: str, aliases: Dict[str, str] | None = None
) -> str:
    """Phase 178 IDENT-01: the ONE title normalizer in the codebase.

    Collapses the three prior copies — the private compliance-only
    normalizer formerly in ``quirk/engine/findings_evaluator.py``,
    this module's own inline loop, and the ad-hoc reimplementation in
    ``tests/fixtures/chaos_lab_findings.py`` — into a single public
    function. Callers select WHICH policy table to apply via ``aliases``;
    the function itself is policy-agnostic.

    Matching is LONGEST-PREFIX-FIRST: the alias table is sorted by prefix
    length, descending, so e.g. "Severely outdated Python cryptography
    package (" wins over any shorter overlapping prefix. The table is
    sorted INLINE on every call rather than cached, because ``aliases`` is
    now a parameter (not a fixed module global) and both tables in this
    module are 6-7 entries — O(n log n) on n<=7 per finding dispatch is
    negligible (see threat register T-178-12). This is a deliberate
    simplicity choice, not an oversight.

    Args:
        title: the raw, possibly-interpolated finding title.
        aliases: the alias table to apply. Defaults to
            ``TITLE_PREFIX_ALIASES`` (the COMPLIANCE policy) so every
            existing compliance caller is behavior-identical. Pass
            ``FINGERPRINT_TITLE_ALIASES`` for the IDENTITY policy — the
            two tables deliberately differ (see T-178-01).

    Returns:
        The alias value on a prefix match; the title verbatim otherwise.
    """
    table = TITLE_PREFIX_ALIASES if aliases is None else aliases
    for prefix in sorted(table, key=len, reverse=True):
        if title.startswith(prefix):
            return table[prefix]
    return title


# Phase 178 T-178-01: prefixes whose interpolated segment is a DISCRIMINATOR,
# not volatile noise — {name} distinguishes genuinely different container
# crypto library findings at the same host:port. The prefix mechanism can
# only strip from the END of the matched prefix onward, so it cannot keep
# {name} while dropping {version} — excluding the whole prefix from the
# IDENTITY table is the only way to preserve {name} as a discriminator.
# The COMPLIANCE table (TITLE_PREFIX_ALIASES) legitimately collapses these
# same two prefixes — compliance framework mapping only cares "is this
# finding class present", not "which library" — so the two policies
# genuinely diverge here, on purpose.
#
# Phase 243 GUIDE-02 (D-05a): the eight crypto prefixes below follow the same
# rule. Their interpolated segment names a distinct certificate subject,
# algorithm or key (all six templates are PRESERVE_IDENTITY in
# TITLE_IDENTITY_CLASS), so compliance collapses them but identity must not.
# The two "...: RSA-" SAML prefixes (243-REVIEW WR-02) are listed for the same
# reason: the key size after them is part of the identity.
_IDENTITY_BEARING_PREFIXES: FrozenSet[str] = frozenset({
    "Container image uses quantum-vulnerable crypto library (",
    "Container image contains crypto library (",
    "Code-signing certificate expired: ",
    "Code-signing certificate expiring within 90 days: ",
    "Code-signing certificate uses weak algorithm: ",
    "OIDC RS-family algorithm: ",
    "Weak SAML encryption certificate: ",
    "Weak SAML signing certificate: ",
    "Weak SAML encryption certificate: RSA-",
    "Weak SAML signing certificate: RSA-",
})


# Phase 178 IDENT-01: the IDENTITY policy table consumed by
# quirk.ticketing.base.TicketingChannel.compute_fingerprint (source site:
# quirk/dashboard/api/routes/scan.py:200). DERIVED from TITLE_PREFIX_ALIASES
# at import time (T-178-10) — NOT hand-maintained — so a future edit to the
# compliance table cannot silently leave the identity table stale. Deriving
# rather than hand-copying is the point: two independently-maintained
# parallel tables is the exact drift defect this phase exists to fix.
#
# Two differences from TITLE_PREFIX_ALIASES:
#   1. The two _IDENTITY_BEARING_PREFIXES entries are EXCLUDED — {name} is a
#      discriminator for identity even though it is not for compliance.
#   2. One NEW entry is ADDED: the cert-expiry title. This is the
#      demonstrated daily-churn defect IDENT-01 fixes — days_to_expiry
#      decrements every re-scan while the underlying certificate (and thus
#      the underlying finding) has not changed at all. NOTE (Phase 270
#      D-18): on the TICKET path this entry never fires, because the CLI
#      finding title is the constant "TLS certificate expiring within 30
#      days"; "Certificate expiring in {N} day(s)" exists only in the
#      dashboard deriver. The entry is kept because removing it would change
#      fingerprints on remediation/storyline paths that feed a dashboard
#      title; on the ticket path it is a no-op. The five container-image
#      families (End-of-life, Severely outdated / Outdated Python
#      cryptography, Outdated pyOpenSSL, Outdated libgcrypt) are what
#      actually re-keyed on the ticket path.
FINGERPRINT_TITLE_ALIASES: Dict[str, str] = {
    prefix: canonical
    for prefix, canonical in TITLE_PREFIX_ALIASES.items()
    if prefix not in _IDENTITY_BEARING_PREFIXES
}
FINGERPRINT_TITLE_ALIASES["Certificate expiring in "] = "Certificate expiring soon"


# Phase 178 IDENT-01: classification of all 22 `title=f"..."` interpolation
# sites in the codebase (measured via `grep -rn 'title=f"' quirk/`). Keys are
# the AST literal-only template — constant string parts joined, with each
# FormattedValue (interpolated expression) dropped — matching the form
# tests/fixtures/chaos_lab_findings.py produces.
#
# Classification rule (verbatim — apply this rule to any 23rd title added
# later, do not eyeball it):
#
#   Normalize an interpolated segment out of the fingerprint ONLY when it is
#   VOLATILE — it changes between re-scans while the underlying finding
#   remains unremediated. PRESERVE it when it is a DISCRIMINATOR — two
#   genuinely different findings at the same (host, port) can differ only in
#   that segment. When neither is demonstrated, the default is PRESERVE: a
#   false merge is unrecoverable, a false split is merely noisy.
TITLE_IDENTITY_CLASS: Dict[str, str] = {
    # scan.py:146 — ep.tls_version is stable for an unremediated endpoint.
    "Legacy TLS version: ": "PRESERVE_IDENTITY",
    # scan.py:200 — days_to_expiry decrements daily; THE demonstrated defect.
    "Certificate expiring in  day(s)": "NORMALIZE",
    # findings_evaluator.cert_key_quantum_findings (Phase 256 D-14) — the
    # certificate key algorithm is stable for an unremediated endpoint. This
    # replaces the retired dashboard "Quantum-{qs} algorithm: {alg}" title.
    "TLS certificate uses quantum-vulnerable  key": "PRESERVE_IDENTITY",
    # scan.py:350 — DISCRIMINATOR: service_detail is etype:{id}:{name}:{sev},
    # one row per etype at one host:port.
    "Kerberos weak etype: ": "PRESERVE_IDENTITY",
    # scan.py:377 — alg stable.
    "OIDC RS-family algorithm: ": "PRESERVE_IDENTITY",
    # scan.py:412 — alg/size stable.
    "Weak SAML signing certificate: -": "PRESERVE_IDENTITY",
    # 2026-09-14 — sibling of the line above. A SAML IdP publishes a
    # KeyDescriptor per USE, so the SAME certificate can appear as two endpoint
    # rows (use=signing, use=encryption, identical serial); the encryption row
    # was previously mis-titled "signing". PRESERVE_IDENTITY by the rule stated
    # above: `use` is a DISCRIMINATOR, not volatile — two genuinely different
    # findings at one (host, port) can differ only in that segment, and it does
    # not change between re-scans. alg/size stable, as for the signing title.
    "Weak SAML encryption certificate: -": "PRESERVE_IDENTITY",
    # scan.py:459 — DISCRIMINATOR: a zone can hit several
    # _DNSSEC_WEAK_MAP conditions (map now in engine/findings_evaluator.py).
    "DNSSEC: ": "PRESERVE_IDENTITY",
    # scan.py:620 — proto IS the resource identifier; also start-interpolated,
    # unreachable by startswith.
    " encryption posture": "NOT_IDENTITY_RELEVANT",
    # routes/scan.py _derive_dar_findings (235.3-02) — proto IS the resource
    # identifier, host:port carries identity; same shape as the line above.
    " connection failed": "NOT_IDENTITY_RELEVANT",
    # routes/scan.py _derive_dar_findings (235.3 review C-CR-01) — the
    # connected-but-incomplete sibling of the line above (insufficient-
    # privilege); proto IS the resource identifier, host:port carries identity.
    " posture incomplete": "NOT_IDENTITY_RELEVANT",
    # scan.py:666 — bucket name IS the identity.
    "S3 bucket ": "NOT_IDENTITY_RELEVANT",
    # scan.py:686 — account/container ARE the identity.
    "Azure Blob /": "NOT_IDENTITY_RELEVANT",
    # scan.py:702 — namespace IS the identity.
    "K8s secrets in namespace ": "NOT_IDENTITY_RELEVANT",
    # scan.py:725 — provider IS the identity; start-interpolated.
    " cluster etcd encryption": "NOT_IDENTITY_RELEVANT",
    # findings_evaluator.py:166 — pre-existing alias "End-of-life "; one
    # OpenSSL install per image, no discriminator.
    "End-of-life  in container image": "NORMALIZE",
    # findings_evaluator.py:181 — T-178-01: {name} is a DISCRIMINATOR;
    # compliance may collapse it, identity must not.
    "Container image uses quantum-vulnerable crypto library (@)": "PRESERVE_IDENTITY",
    # findings_evaluator.py:203 — version only; package name baked into the
    # literal.
    "Severely outdated Python cryptography package () in container image": "NORMALIZE",
    # findings_evaluator.py:219 — as above.
    "Outdated Python cryptography package () in container image": "NORMALIZE",
    # findings_evaluator.py:237 — as above.
    "Outdated pyOpenSSL package () in container image": "NORMALIZE",
    # findings_evaluator.py:254 — as above.
    "Outdated libgcrypt () in container image": "NORMALIZE",
    # findings_evaluator.py:266 — as #14 (T-178-01 discriminator).
    "Container image contains crypto library (@)": "PRESERVE_IDENTITY",
    # findings_evaluator.py:1026 — cert_subject names WHICH cert; a reissued
    # cert is a genuinely different finding.
    "Code-signing certificate expired: ": "PRESERVE_IDENTITY",
    # findings_evaluator.py:1045 — as above.
    "Code-signing certificate expiring within 90 days: ": "PRESERVE_IDENTITY",
    # findings_evaluator.py:1080 — as above.
    "Code-signing certificate uses weak algorithm: ": "PRESERVE_IDENTITY",
    # findings_evaluator.py:601 — DISCRIMINATOR: host is the failed source
    # repository; two failed repos are two distinct findings.
    "Source scan incomplete for ": "PRESERVE_IDENTITY",
}


COMPLIANCE_MAP: Dict[str, List[Dict[str, Any]]] = {
    # ── PCI 4.2.1 + HIPAA §164.312(e)(1) family — plaintext / weak transit
    "Plaintext HTTP service detected": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    # NB: parens preserved verbatim — findings_evaluator.py:553 emits this exact string.
    "Legacy TLS versions allowed (TLS 1.0/1.1)": [
        _pci("4.2.1"),
        _pci("4.2.1.1"),
        _hipaa("§164.312(e)(1)"),
        _fips("Not-Approved (SP 800-131A R2)"),
        _soc2("CC6.6"), _soc2("CC6.7"), _iso("8.26"),
    ],
    "Legacy TLS cipher suites accepted": [
        _pci("4.2.1"),
        _hipaa("§164.312(e)(1)"),
        _fips("Not-Approved (SP 800-131A R2)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    # ── PCI 4.2.1.1 — cert/key inventory
    "TLS certificate expired": [_pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24")],
    "TLS certificate expiring within 30 days": [_pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24")],
    "TLS certificate is self-signed": [_pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24")],
    "TLS certificate issued by untrusted CA": [_pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24")],
    # ── PCI 6.3.3 + HIPAA §164.312(a)(2)(iv) + FIPS — undersized keys
    "TLS certificate uses undersized RSA key": [
        _pci("6.3.3"),
        _hipaa("§164.312(a)(2)(iv)"),
        _fips("Not-Approved (SP 800-131A R2: RSA <2048)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # Phase 238 D-34 (DETECT-07): weak leaf signature hash (SHA-1/MD5/MD4/MD2).
    "TLS certificate uses a weak signature hash": [
        _pci("4.2.1.1"),
        _fips("Not-Approved (SP 800-131A R2: SHA-1 signatures)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    "TLS certificate uses undersized ECDSA key": [
        _pci("6.3.3"),
        _hipaa("§164.312(a)(2)(iv)"),
        _fips("Not-Approved (SP 800-186: curve <256-bit)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # ── Quantum-vulnerable strong-but-deprecated keys
    "TLS certificate uses quantum-vulnerable RSA key": [
        _pci("6.3.3"),
        _fips("Approved with Deprecation 2030/2035 (NIST IR 8547)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    "TLS certificate uses quantum-vulnerable ECDSA key": [
        _pci("6.3.3"),
        _fips("Approved with Deprecation 2030/2035 (NIST IR 8547)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # ── Email TLS family
    "STARTTLS downgrade risk on SMTP": [
        _pci("4.2.1"), _hipaa("§164.312(e)(2)(ii)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Weak cipher suite on email TLS endpoint": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Weak TLS cipher suites accepted": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Non-PFS cipher suite on email TLS endpoint": [_pci("4.2.1"), _soc2("CC6.7"), _iso("8.26")],
    # Phase 265 D-02: a mail server that answers on a STARTTLS port without
    # offering STARTTLS. Mirrors the plaintext-broker transmission-encryption
    # controls below and carries THEIR existing verification date through the
    # helpers. This is not a fresh attestation: the control text was not
    # re-read for this title, and no date constant was bumped for it.
    "Mail service does not offer STARTTLS": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    # ── Broker plaintext / weak family
    "Plaintext Kafka listener detected": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Plaintext AMQP listener detected": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    # NB: parens preserved verbatim — findings_evaluator.py:931 emits this exact string.
    "Plaintext Redis listener (no auth)": [
        _pci("4.2.1"),
        _pci("8.3.2"),
        _hipaa("§164.312(e)(1)"),
        _soc2("CC6.6"), _soc2("CC6.7"), _iso("8.26"),
    ],
    "Weak cipher suite on broker TLS endpoint": [
        _pci("4.2.1"), _hipaa("§164.312(e)(1)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    # ── Container findings — keys are CANONICAL FORMS (TITLE_PREFIX_ALIASES targets)
    "End-of-life in container image": [
        _pci("6.3.3"),
        _fips("Not-Approved (legacy crypto library default primitives)"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Container image uses quantum-vulnerable crypto library": [
        _fips("Approved with Deprecation 2030/2035 (NIST IR 8547)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    "Severely outdated Python cryptography package in container image": [
        _pci("6.3.3"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Outdated Python cryptography package in container image": [
        _pci("6.3.3"),
        _soc2("CC6.7"), _iso("8.26"),
    ],
    "Outdated pyOpenSSL package in container image": [_pci("6.3.3"), _soc2("CC6.7"), _iso("8.26")],
    "Outdated libgcrypt in container image": [_pci("6.3.3"), _soc2("CC6.7"), _iso("8.26")],
    # ── Phase 243 GUIDE-02 (D-05): crypto orphans. Every entry copies builder
    # calls verbatim from the named mirror title above; no new control text,
    # no new verified date. Interpolated titles reach these canonical keys
    # through TITLE_PREFIX_ALIASES.
    # Mirror: "TLS certificate expired".
    "Code-signing certificate expired": [
        _pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: "TLS certificate expiring within 30 days".
    "Code-signing certificate expiring within 90 days": [
        _pci("4.2.1.1"), _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: controls shared by "TLS certificate uses undersized RSA key",
    # "TLS certificate uses undersized ECDSA key" and "TLS certificate uses a
    # weak signature hash" (the finding covers weak-rsa-key, weak-ec-key and
    # weak-signing-alg, so no single PCI/FIPS line holds for all three).
    "Code-signing certificate uses weak algorithm": [
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: "TLS certificate uses quantum-vulnerable RSA key".
    "OIDC RS-family algorithm": [
        _pci("6.3.3"),
        _fips("Approved with Deprecation 2030/2035 (NIST IR 8547)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: "TLS certificate uses a weak signature hash".
    "SHA-1 algorithm URI detected in SAML metadata": [
        _pci("4.2.1.1"),
        _fips("Not-Approved (SP 800-131A R2: SHA-1 signatures)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: controls shared by "TLS certificate uses undersized RSA key" and
    # "TLS certificate uses undersized ECDSA key" (no FIPS line kept). Since
    # 243-REVIEW WR-02 only RSA-keyed titles reach this key (see the
    # "...: RSA-" prefix in TITLE_PREFIX_ALIASES); non-RSA titles resolve to
    # the "(non-RSA key)" entry in UNMAPPED_TITLES.
    "Weak SAML encryption certificate": [
        _pci("6.3.3"), _hipaa("§164.312(a)(2)(iv)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
    # Mirror: same as "Weak SAML encryption certificate".
    "Weak SAML signing certificate": [
        _pci("6.3.3"), _hipaa("§164.312(a)(2)(iv)"),
        _soc2("CC6.6"), _iso("8.24"),
    ],
}


# Phase 49 D-04: titles intentionally NOT mapped to compliance frameworks.
# Each entry MUST carry an inline `# ` comment justifying omission.
UNMAPPED_TITLES: FrozenSet[str] = frozenset({
    # Ed25519/Ed448/DSA/EC certificate keys (the literal-only template of the
    # f-string title); no control mapping verified (Phase 256 D-08).
    "TLS certificate uses quantum-vulnerable  key",
    # Coverage-gap advisory — informational about scanner availability.
    "Scanner skipped — optional extra not installed",
    # Scan-execution failure surfacing — describes scanner state.
    "TLS handshake blocked assessment",
    # Scan-execution state after a completed handshake (Phase 256 D-17): the
    # capability enumeration failed; describes scanner state, not a control.
    "TLS capability enumeration incomplete",
    # Informational; mTLS being required indicates already-secure config.
    "mTLS required",
    # Informational protocol observation — no direct control implication.
    "Informational protocol observation",
    # Forward-looking advisory; no current control violation.
    "SSH quantum planning advisory",
    # Discovery-time observation; control implication only after follow-up scanner.
    "Unknown open service",
    # Informational baseline — container has crypto library; no defect implied.
    # Canonical alias for findings_evaluator.py:266 f-string family.
    "Container image contains crypto library",
    # Score-neutral configuration advisory (config_advisory); no control mapping.
    "JWKS fetched with TLS certificate verification disabled",
    # Phase 230 DETECT-05: token-construction finding; no control mapping verified
    # against a source (D-16a). Do not add via _pci()/_soc2()/_iso() without reading
    # the control text and stamping a new verified date.
    "Bearer token is unsigned (alg:none)",
    # Phase 271 D-01 (FUZZ-09): REST fuzz findings. No control mapping verified
    # against a source; a compliance mapping is a dated control attestation, so
    # do not add via _pci()/_soc2()/_iso() without reading the control text and
    # stamping a new verified date. The TLS-shaped fuzz titles reuse the TLS
    # scanner's mapped titles (D-07).
    "JWT algorithm confusion: server accepted a forged HS256 token",
    "HSTS header missing on HTTPS API",
    "Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)",
    # Phase 278 SPEC-04 (D-05): OpenAPI document findings. Statements read from a spec,
    # not observations of a port; no control mapping verified against a source. Do not
    # add via _pci()/_soc2()/_iso() without reading the control text and stamping a new
    # verified date.
    "API spec declares a plaintext HTTP server",
    "API operations without authentication",
    # Phase 238 IDENT-05: JWKS key findings; no control mapping verified against a
    # source. Do not add via _pci()/_soc2()/_iso() without reading the control text
    # and stamping a new verified date.
    "JWKS key declares alg:none",
    "JWKS publishes secret key material",
    "JWKS key uses a symmetric (HMAC) algorithm",
    "JWKS key uses undersized RSA key",
    # Phase 243 GUIDE-02 (D-06): coverage-gap advisory — no endpoint answered,
    # so this is scanner state, not a control violation.
    "Connector skipped — no target answered",
    # Phase 265 D-09 (DETECT-10): coverage notice for target hosts the email
    # scanner did not probe; scanner state, not a control violation.
    "Email scanner did not probe some target hosts",
    # Phase 277 D-02 (DETECT-15): the broker stage's twin notice.
    "Broker scanner did not probe some target hosts",
    # Phase 276 D-04/D-10 (ADCS-12, DNSSEC-10): AD CS and DNSSEC checks that
    # gave no result; scanner coverage state, not a control violation.
    "AD CS checks not completed",
    "DNSSEC checks not completed",
    # Phase 247 review WR-02: sibling for an invalid-config skip (every entry
    # refused before any probe); scanner state, not a control violation.
    "Connector skipped — configuration entries refused",
    # Phase 243 GUIDE-02 (D-06): sibling of the optional-extra advisory; a
    # missing external tool is scanner state, not a control violation.
    "Scanner skipped — required tool not installed",
    # 243-REVIEW WR-02: non-RSA weak SAML certificate titles. The P-256 false
    # positive (LEDGER 261201-saml-p256-certificate-reported-weak-critical) is
    # fixed: since Phase 255 EC keys are judged by curve size, so only an EC
    # key below 256 bits yields a (HIGH) finding. These titles stay unmapped,
    # so that EC < 256 finding carries no undersized-key control (A-13).
    # RSA-keyed titles still map (see TITLE_PREFIX_ALIASES).
    "Weak SAML encryption certificate (non-RSA key)",
    "Weak SAML signing certificate (non-RSA key)",
    # Phase 243 GUIDE-02 (D-06): AST template form (trailing space) of
    # f"Source scan incomplete for {host}"; incomplete coverage of one
    # repository is scanner state, not a control violation.
    "Source scan incomplete for ",
    # Phase 256 D-08: identity title; a compliance mapping is a dated control
    # attestation (ledger 261207-identity-finding-titles-have-no-compliance-mapping).
    "Kerberos weak etype: ",
    # Phase 256 D-08: identity title (same ledger row as Kerberos above).
    "DNSSEC: ",
    # Phase 256 D-08: S/MIME and AD CS identity titles (same ledger row as
    # Kerberos above); an unmapped title carries no control attestation.
    "S/MIME certificate uses a weak signature hash",
    "S/MIME certificate uses undersized RSA key",
    "S/MIME certificate expired",
    "AD CS CA certificate uses a weak signature hash",
    "AD CS CA certificate uses undersized RSA key",
    "AD CS certificate template allows ESC1 escalation",
    "AD CS certificate template allows ESC2 escalation",
    "AD CS certificate template allows ESC3 escalation",
    "AD CS certificate template carries the Subordinate CA EKU",
    "AD CS escalation checks not observable over LDAP",
})


def check_compliance_staleness(
    today: datetime.date | None = None,
) -> List[Dict[str, Any]]:
    """QC-05: Production compliance staleness gate (365-day cadence).

    Iterates every entry in COMPLIANCE_MAP and checks whether its
    ``last_verified`` date is older than ``STALENESS_THRESHOLD_DAYS``.

    A MALFORMED or unparseable ``last_verified`` value is treated as a
    FAILURE (it appears in the returned stale list with ``malformed=True``)
    so that corrupt entries cannot silently escape the gate.

    Args:
        today: reference date (default: datetime.date.today()).  Injected
               in tests to avoid calendar drift.

    Returns:
        A list of dicts describing each stale or malformed entry::

            [{"title": str, "framework": str, "last_verified": str,
              "age_days": int,  # -1 when malformed
              "malformed": bool}]

        An empty list means all entries are fresh.

    Raises:
        RuntimeError: when any stale or malformed entry is found, so that
                      callers such as ``status_report`` can surface the
                      problem.  The exception message lists all violations.
    """
    reference = today or datetime.date.today()
    violations: List[Dict[str, Any]] = []
    for title, entries in COMPLIANCE_MAP.items():
        for entry in entries:
            raw = entry.get("last_verified", "")
            try:
                verified = datetime.date.fromisoformat(raw)
            except (TypeError, ValueError):
                violations.append(
                    {
                        "title": title,
                        "framework": entry.get("framework", ""),
                        "last_verified": raw,
                        "age_days": -1,
                        "malformed": True,
                    }
                )
                continue
            age = (reference - verified).days
            if age > STALENESS_THRESHOLD_DAYS:
                violations.append(
                    {
                        "title": title,
                        "framework": entry.get("framework", ""),
                        "last_verified": raw,
                        "age_days": age,
                        "malformed": False,
                    }
                )
    if violations:
        lines = []
        for v in violations:
            detail = "malformed date" if v["malformed"] else f"{v['age_days']} days old"
            lines.append(f"  {v['framework']} / {v['title']!r}: {detail}")
        raise RuntimeError(
            f"Compliance map has {len(violations)} stale or malformed "
            f"entr{'y' if len(violations) == 1 else 'ies'} "
            f"(threshold: {STALENESS_THRESHOLD_DAYS} days):\n"
            + "\n".join(lines)
        )
    return violations


def status_report(format: str = "text") -> None:
    """Print per-framework version + last_verified + source_url to stdout.

    Also runs the compliance staleness gate (QC-05) so stale or malformed
    entries are surfaced at `quirk compliance status` time.

    Used by `quirk compliance status` (D-05, COMPLY-09)."""
    # QC-05: surface staleness in the production CLI path.  Exceptions are
    # caught and printed as warnings rather than aborting the status display,
    # so operators still see the full table alongside the staleness alert.
    # Phase 243 GUIDE-03 (D-08): the reference date honours
    # QUIRK_CI_STALENESS_OVERRIDE_DATE like the other catalog status commands.
    # check_compliance_staleness()'s own default (the CI gate) does not.
    # D-08a: in JSON mode the warning goes to stderr so stdout stays JSON.
    try:
        check_compliance_staleness(
            today=resolve_today("Compliance status", logger)
        )
    except RuntimeError as exc:
        stream = sys.stderr if format == "json" else sys.stdout
        print(f"WARNING: {exc}\n", file=stream)

    seen: Dict[str, Dict[str, Any]] = {}
    for entries in COMPLIANCE_MAP.values():
        for e in entries:
            key = e["framework"]
            # Keep the OLDEST last_verified per framework (worst-case staleness signal).
            if (
                key not in seen
                or datetime.date.fromisoformat(e["last_verified"])
                < datetime.date.fromisoformat(seen[key]["last_verified"])
            ):
                seen[key] = {
                    "framework": e["framework"],
                    "version": e["version"],
                    "last_verified": e["last_verified"],
                    "source_url": e["source_url"],
                }
    if format == "json":
        import json as _json
        print(_json.dumps(seen, indent=2, sort_keys=True))
        return
    print(f"{'Framework':<20} {'Version':<14} {'Last Verified':<14} Source URL")
    print("-" * 100)
    for fw in sorted(seen):
        row = seen[fw]
        print(
            f"{row['framework']:<20} {row['version']:<14} "
            f"{row['last_verified']:<14} {row['source_url']}"
        )


__all__ = [
    "COMPLIANCE_MAP",
    "UNMAPPED_TITLES",
    "TITLE_PREFIX_ALIASES",
    "STALENESS_THRESHOLD_DAYS",
    "check_compliance_staleness",
    "status_report",
    "normalize_finding_title",
    "FINGERPRINT_TITLE_ALIASES",
    "_IDENTITY_BEARING_PREFIXES",
    "TITLE_IDENTITY_CLASS",
]
