"""Phase 178 IDENT-01 (Plan 178-04): the single normalize_finding_title.

Proves the ONE normalizer function behaves identically to the prior
compliance-only implementation for the COMPLIANCE policy table, AND
diverges correctly from it for the IDENTITY policy table on the two
_IDENTITY_BEARING_PREFIXES titles (T-178-01) and the one new cert-expiry
entry (the demonstrated daily-churn defect this plan fixes).
"""
from __future__ import annotations

from quirk.compliance import (
    FINGERPRINT_TITLE_ALIASES,
    TITLE_IDENTITY_CLASS,
    TITLE_PREFIX_ALIASES,
    normalize_finding_title,
)


def test_default_table_matches_compliance_behavior():
    assert (
        normalize_finding_title("Outdated libgcrypt (1.8.5) in container image")
        == "Outdated libgcrypt in container image"
    )


def test_no_matching_prefix_returns_verbatim():
    title = "Plaintext HTTP service detected"
    assert normalize_finding_title(title) == title


def test_cert_expiry_normalizes_to_stable_title_under_fingerprint_policy():
    a = normalize_finding_title(
        "Certificate expiring in 30 day(s)", FINGERPRINT_TITLE_ALIASES
    )
    b = normalize_finding_title(
        "Certificate expiring in 29 day(s)", FINGERPRINT_TITLE_ALIASES
    )
    assert a == b == "Certificate expiring soon"


def test_identity_bearing_container_title_preserved_under_fingerprint_policy():
    title = (
        "Container image uses quantum-vulnerable crypto library "
        "(libssl1.1@1.1.1w)"
    )
    assert normalize_finding_title(title, FINGERPRINT_TITLE_ALIASES) == title


def test_same_identity_bearing_title_still_collapses_under_compliance_policy():
    title = (
        "Container image uses quantum-vulnerable crypto library "
        "(libssl1.1@1.1.1w)"
    )
    assert (
        normalize_finding_title(title)
        == "Container image uses quantum-vulnerable crypto library"
    )


def test_title_identity_class_is_exhaustive_and_closed_vocabulary():
    # 26 since 2026-11-06: " posture incomplete" (235.3 review C-CR-01, the
    # insufficient-privilege PostgreSQL Data at Rest row title).
    #
    # 25 since 2026-11-06: " connection failed" (Phase 235.3-02, the failed
    # PostgreSQL/MySQL Data at Rest row title; classified in 24348d12).
    #
    # 24 since 2026-11-05: "Source scan incomplete for " (Phase 235.1 WR-01/IN-01,
    # one finding per failed source repository) was added.
    #
    # 23 since 2026-09-14: "Weak SAML encryption certificate: -" was added
    # alongside the pre-existing signing title, because a SAML IdP publishes a
    # KeyDescriptor per USE and the encryption row was being mis-titled
    # "signing".
    #
    # NOTE: this literal is a tripwire, not the real exhaustiveness check —
    # `tests/test_compliance_title_join.py::test_every_interpolated_title_is_classified`
    # is, and it regenerates its occurrence set from the source AST on every run
    # (in both directions: unclassified AND stale). Bumping this number without
    # that gate passing proves nothing.
    assert len(TITLE_IDENTITY_CLASS) == 26
    assert set(TITLE_IDENTITY_CLASS.values()) <= {
        "NORMALIZE",
        "PRESERVE_IDENTITY",
        "NOT_IDENTITY_RELEVANT",
    }


def test_fingerprint_table_derived_size():
    # 16 compliance entries (7 + the Phase 236 D-21 max-legacy-TLS alias
    # + the 6 Phase 243 GUIDE-02 crypto prefixes + the 2 243-REVIEW WR-02
    # "...: RSA-" SAML prefixes) - 10 identity-bearing prefixes (2 container
    # + the same 8 crypto) + 1 new cert entry = 7.
    # Phase 277 D-06 adds one alias that is not identity-bearing
    # ("Plaintext Redis listener"): 17 compliance entries, 8 fingerprint entries.
    assert len(FINGERPRINT_TITLE_ALIASES) == 8
    assert len(TITLE_PREFIX_ALIASES) == 17
