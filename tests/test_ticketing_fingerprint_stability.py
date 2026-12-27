"""IDENT-01 fingerprint stability + T-178-01 collision guards (Phase 178 Plan 01).

`TicketingChannel.compute_fingerprint` (quirk/ticketing/base.py) computes
SHA256(f"{host}:{port}::{title}"). Its docstring claims "stable across
re-scans (TICKET-03)" — a claim this test file falsifies for the cert-expiry
title interpolated at `quirk/dashboard/api/routes/scan.py:200`
(`f"Certificate expiring in {days_to_expiry} day(s)"`). Because
`days_to_expiry` changes by 1 every day, the fingerprint mints a brand-new
ticket daily instead of tracking one finding across re-scans.

This file has two jobs, deliberately asymmetric (see 178-CONTEXT.md /
178-01-PLAN.md rationale):

  1. `test_cert_expiry_fingerprint_stable_across_day_boundary` — proves the
     defect is fixed. Was RED (strict-expected-failure) prior to Plan
     178-04; that marker has now been removed because `quirk.compliance.
     FINGERPRINT_TITLE_ALIASES` normalizes the volatile `days_to_expiry`
     segment out of the fingerprint (see compute_fingerprint's docstring).

  2. The T-178-01 collision guards below — proof that the eventual fix does
     NOT over-normalize. Over-normalizing two DIFFERENT vulnerable container
     crypto libraries at the same host:port down to one fingerprint would
     silently merge two distinct findings; the second library would never
     get its own ticket (dispatch_finding's dedup branch would treat it as
     a rediscovery of the first). This loss is unrecoverable, unlike the
     day-boundary defect's mere duplicate-ticket annoyance — the asymmetry
     is why these guards exist and must never regress.

Guarded interpolation sites (verified this session):
  - quirk/dashboard/api/finding_derivation.py (cert-expiry f-string; moved out of routes/scan.py in Phase 236-03)
    -> f"Certificate expiring in {days_to_expiry} day(s)"
  - quirk/engine/findings_evaluator.py:181
    -> f"Container image uses quantum-vulnerable crypto library ({name}@{version})"
"""
from __future__ import annotations

from quirk.ticketing.base import TicketingChannel


def _finding(title: str, host: str = "10.0.0.1", port: int = 443) -> dict:
    """Minimal finding dict — compute_fingerprint reads only host/port/title."""
    return {"host": host, "port": port, "title": title}


# ---------------------------------------------------------------------------
# Day-boundary stability guard (IDENT-01) — RED today, GREEN after Plan 04
# ---------------------------------------------------------------------------


def test_cert_expiry_fingerprint_stable_across_day_boundary():
    """Same cert, day 30 vs day 29, MUST yield the same fingerprint.

    Covers the dashboard-title alias path ("Certificate expiring in {N}
    day(s)" exists only in the dashboard deriver), NOT the ticket path: the
    CLI finding title is the constant "TLS certificate expiring within 30
    days", so this alias never fires on the ticket path (Phase 270 D-18).

    Today compute_fingerprint hashes the full interpolated title verbatim,
    so "...30 day(s)" and "...29 day(s)" hash to different digests. This
    means every daily re-scan mints a fresh Jira/ServiceNow ticket for the
    same underlying finding instead of recognizing it as a rediscovery.
    """
    title_30 = "Certificate expiring in 30 day(s)"
    title_29 = "Certificate expiring in 29 day(s)"
    finding_30 = _finding(title_30)
    finding_29 = _finding(title_29)

    fp_30 = TicketingChannel.compute_fingerprint(finding_30)
    fp_29 = TicketingChannel.compute_fingerprint(finding_29)

    assert fp_30 == fp_29, (
        f"Fingerprint changed across a day boundary for the same certificate: "
        f"title={title_30!r} -> {fp_30}, title={title_29!r} -> {fp_29}. "
        f"This mints a new ticket every day instead of tracking one finding "
        f"across re-scans (IDENT-01)."
    )


def test_cert_expiry_fingerprint_differs_across_hosts():
    """Counterweight: identical title, different host, MUST differ.

    Stops the eventual fix from degenerating into "normalize everything to
    a constant" — host is a genuine discriminator and must survive
    normalization of the volatile days_to_expiry segment.
    """
    title = "Certificate expiring in 30 day(s)"
    finding_a = _finding(title, host="10.0.0.1")
    finding_b = _finding(title, host="10.0.0.2")

    fp_a = TicketingChannel.compute_fingerprint(finding_a)
    fp_b = TicketingChannel.compute_fingerprint(finding_b)

    assert fp_a != fp_b, (
        f"Two DIFFERENT hosts (10.0.0.1 vs 10.0.0.2) with the same cert-expiry "
        f"title collided into one fingerprint ({fp_a}). Host is a genuine "
        f"identity discriminator and must not be normalized away."
    )


# ---------------------------------------------------------------------------
# T-178-01 — collision guard
#
# The version-churn tradeoff below is a deliberate, documented position, not
# an oversight: {name} and {version} in the container-crypto-library title
# family cannot be separated by TITLE_PREFIX_ALIASES' prefix mechanism, so
# preserving both as discriminators (i.e. NOT normalizing {version} away)
# outranks suppressing version-bump churn. Under-normalizing here merely
# produces a duplicate ticket on a library upgrade, which is annoying but
# fully recoverable. Over-normalizing would merge two distinct libraries
# under one fingerprint and silently drop the second finding — unrecoverable.
# ---------------------------------------------------------------------------


def test_two_distinct_container_libraries_do_not_collide():
    """Two DIFFERENT vulnerable libraries at the same host:port MUST differ.

    GREEN today; must STAY green after Plan 178-04's normalizer change.
    """
    title_libssl = (
        "Container image uses quantum-vulnerable crypto library "
        "(libssl1.1@1.1.1w)"
    )
    title_libgcrypt = (
        "Container image uses quantum-vulnerable crypto library "
        "(libgcrypt20@1.8.5)"
    )
    finding_libssl = _finding(title_libssl, host="10.0.0.5", port=443)
    finding_libgcrypt = _finding(title_libgcrypt, host="10.0.0.5", port=443)

    fp_libssl = TicketingChannel.compute_fingerprint(finding_libssl)
    fp_libgcrypt = TicketingChannel.compute_fingerprint(finding_libgcrypt)

    assert fp_libssl != fp_libgcrypt, (
        f"Two distinct vulnerable libraries (libssl1.1 vs libgcrypt20) at the "
        f"same host:port collided into one fingerprint ({fp_libssl}). This "
        f"means dispatch_finding takes the add_rediscovery_comment branch and "
        f"the second library never gets its own ticket (T-178-01)."
    )


def test_same_library_different_version_may_share_or_differ_is_pinned():
    """Same library, different version, MUST differ — pinned position.

    {version} is deliberately NOT normalized away for the container-crypto-
    library family: {name} and {version} cannot be separated by the
    TITLE_PREFIX_ALIASES prefix mechanism, so preserving the version as a
    discriminator outranks suppressing daily/incidental version churn
    (T-178-01 over the day-boundary defect this file also guards).
    """
    title_old = (
        "Container image uses quantum-vulnerable crypto library "
        "(libssl1.1@1.1.1v)"
    )
    title_new = (
        "Container image uses quantum-vulnerable crypto library "
        "(libssl1.1@1.1.1w)"
    )
    finding_old = _finding(title_old, host="10.0.0.5", port=443)
    finding_new = _finding(title_new, host="10.0.0.5", port=443)

    fp_old = TicketingChannel.compute_fingerprint(finding_old)
    fp_new = TicketingChannel.compute_fingerprint(finding_new)

    assert fp_old != fp_new, (
        f"Same library (libssl1.1) at different versions (1.1.1v vs 1.1.1w) "
        f"collided into one fingerprint ({fp_old}). This is the PINNED "
        f"position (T-178-01): {{name}} and {{version}} cannot be separated "
        f"by TITLE_PREFIX_ALIASES' prefix mechanism, so version is preserved "
        f"as a discriminator rather than normalized away, even though this "
        f"means a version bump alone mints a new ticket."
    )


def test_generic_crypto_library_catchall_does_not_collide():
    """Same as the first collision test, for the generic catch-all title family.

    Guards `TITLE_PREFIX_ALIASES`' "Container image contains crypto library ("
    prefix — the second of the two container-crypto title families that must
    not be over-normalized by Plan 178-04.
    """
    title_openssl = "Container image contains crypto library (openssl@3.0.2)"
    title_libcrypto = "Container image contains crypto library (libcrypto@1.1.1)"
    finding_openssl = _finding(title_openssl, host="10.0.0.5", port=443)
    finding_libcrypto = _finding(title_libcrypto, host="10.0.0.5", port=443)

    fp_openssl = TicketingChannel.compute_fingerprint(finding_openssl)
    fp_libcrypto = TicketingChannel.compute_fingerprint(finding_libcrypto)

    assert fp_openssl != fp_libcrypto, (
        f"Two distinct libraries (openssl vs libcrypto) under the generic "
        f"'Container image contains crypto library (' title family collided "
        f"into one fingerprint ({fp_openssl}). This means the second library "
        f"never gets its own ticket (T-178-01)."
    )


# ---------------------------------------------------------------------------
# Phase 236 D-21: the HIGH max-legacy-TLS report title keeps the fingerprint
# of the LOW title it replaces for the same endpoint.
# ---------------------------------------------------------------------------

_OLD_LEGACY = "Legacy TLS versions allowed (TLS 1.0/1.1)"
_NEW_LEGACY = "Only legacy TLS versions offered (no TLS 1.2+)"


def test_max_legacy_title_keeps_legacy_tls_fingerprint():
    new_fp = TicketingChannel.compute_fingerprint(_finding(_NEW_LEGACY))
    old_fp = TicketingChannel.compute_fingerprint(_finding(_OLD_LEGACY))
    assert new_fp == old_fp
    # remediation_persist hashes through the same staticmethod (~:273).
    import quirk.intelligence.remediation_persist as rp

    assert rp.TicketingChannel.compute_fingerprint(dict(_finding(_NEW_LEGACY))) == old_fp
    # Counterweights: host is a discriminator, and the cipher-suite title
    # must not be merged into the legacy-version identity.
    assert TicketingChannel.compute_fingerprint(
        _finding(_NEW_LEGACY, host="10.0.0.2")
    ) != new_fp
    assert TicketingChannel.compute_fingerprint(
        _finding("Legacy TLS cipher suites accepted")
    ) != new_fp


# ---------------------------------------------------------------------------
# Phase 270-02 (D-16, TICKET-07) — ticket-only fingerprint carries `instance`
# ---------------------------------------------------------------------------

# Digests computed with TicketingChannel.compute_fingerprint at pre-change
# HEAD 6dbfcf5a9aafc37ad882c9a1dffbe5d6ccd3c7ad, BEFORE base.py was edited.
# They are literals on purpose: never derive the expectation from the live
# normaliser. (host, port, title, sha256 hex)
_PRE_CHANGE_CORPUS = [
    ("10.0.0.1", 443, "TLS 1.0 enabled",
     "2b842be116b8e30fa3555c05b31769ee1c8c8773f6f287165f938ad93843bc62"),
    ("10.0.0.2", 22, "SSH weak key exchange diffie-hellman-group1-sha1",
     "dfcb8ab20fb977a5205e8db20a0b009478a880af31b4645af3e1b3bb5432bc25"),
    ("10.0.0.3", 8443,
     "End-of-life OpenSSL 1.0.2k (EOL 2019-12-20) in container image",
     "5a4529508f553012c981ec7510fc9bf59da6a72c1675b215d12e81a0300b3b2e"),
    ("10.0.0.4", 443, "Certificate expiring in 30 day(s)",
     "dda8e0cdc1b7679c4710cc3fbf767f0f873c88109a08b24ccf7372ee8601e93f"),
    ("10.0.0.4", 443, "TLS certificate expiring within 30 days",
     "2c5b288582c27ecad4c83e34641d6f1f6bac9e25cc103dc9cd2d8c7611529769"),
    ("10.0.0.5", 443, "Outdated Python cryptography package (38.0.0 < 41)",
     "b9646ed399ce4c3a404af39daa860f4d41d436267e487689bfdaae9591772201"),
    ("10.0.0.6", None, "RSA-2048 certificate quantum-vulnerable",
     "227e60d218f60619c02899aa0abd51a3e608bf2581ed8d5a875b8f265bda2504"),
]

_JWKS_TITLE = "JWKS endpoint exposes quantum-vulnerable signing key"


def _inst(instance, title: str = _JWKS_TITLE) -> dict:
    f = _finding(title)
    f["instance"] = instance
    return f


def test_ticket_fp_distinct_by_instance():
    a = _inst("kid-a")
    b = _inst("kid-b")
    fp_a = TicketingChannel.compute_ticket_fingerprint(a)
    fp_b = TicketingChannel.compute_ticket_fingerprint(b)
    assert fp_a != fp_b
    assert fp_a != TicketingChannel.compute_fingerprint(a)
    assert fp_b != TicketingChannel.compute_fingerprint(b)


def test_ticket_fp_equals_compute_fingerprint_without_instance():
    for inst in ("ABSENT", None, ""):
        f = _finding(_JWKS_TITLE)
        if inst != "ABSENT":
            f["instance"] = inst
        assert TicketingChannel.compute_ticket_fingerprint(f) == (
            TicketingChannel.compute_fingerprint(f)
        ), f"instance={inst!r}"


def test_instance_less_fingerprints_byte_identical_to_pre_change_formula():
    assert len(_PRE_CHANGE_CORPUS) >= 6
    for host, port, title, digest in _PRE_CHANGE_CORPUS:
        f = {"host": host, "port": port, "title": title}
        assert len(digest) == 64
        assert TicketingChannel.compute_fingerprint(f) == digest, title
        assert TicketingChannel.compute_ticket_fingerprint(f) == digest, title


def test_compute_fingerprint_unchanged_for_instance_bearing_finding():
    with_inst = _inst("kid-a")
    without = _finding(_JWKS_TITLE)
    assert TicketingChannel.compute_fingerprint(with_inst) == (
        TicketingChannel.compute_fingerprint(without)
    )


def test_instance_delimiter_cannot_collide_with_a_title():
    """270 review IN-01: title "T::X" with no instance and title "T" with
    instance "X" are different findings and must not share a fingerprint."""
    no_inst = _finding(f"{_JWKS_TITLE}::abc")
    with_inst = _inst("abc")
    assert TicketingChannel.compute_ticket_fingerprint(no_inst) != (
        TicketingChannel.compute_ticket_fingerprint(with_inst)
    )
    # Same shape with the instance carrying the delimiter.
    a = _inst("x::y", title="T")
    b = _inst("y", title="T::x")
    assert TicketingChannel.compute_ticket_fingerprint(a) != (
        TicketingChannel.compute_ticket_fingerprint(b)
    )


# ---------------------------------------------------------------------------
# Phase 270-02 (D-18, D-19, A-03) — real-evaluator container pins
# ---------------------------------------------------------------------------

_REKEYED_PREFIXES = (
    "End-of-life ",
    "Severely outdated Python cryptography package (",
    "Outdated Python cryptography package (",
    "Outdated pyOpenSSL package (",
    "Outdated libgcrypt (",
)


def _real_container_finding(name: str, version: str) -> dict:
    from quirk.engine.findings_evaluator import _evaluate_container_package

    f = _evaluate_container_package("10.0.0.1", 443, name, version)
    assert f is not None, f"evaluator returned None for {name} {version}"
    return f


def test_container_family_prefixes_normalised_against_real_titles():
    cases = [
        ("openssl", "1.0.2k", "1.1.1w", "End-of-life "),
        ("cryptography", "2.1", "2.9", "Severely outdated Python cryptography package ("),
        ("cryptography", "38.0.0", "39.0.0", "Outdated Python cryptography package ("),
        ("pyopenssl", "18.0", "19.0", "Outdated pyOpenSSL package ("),
        ("libgcrypt20", "1.8.4", "1.8.5", "Outdated libgcrypt ("),
    ]
    for name, v1, v2, prefix in cases:
        a = _real_container_finding(name, v1)
        b = _real_container_finding(name, v2)
        assert a["title"].startswith(prefix), a["title"]
        assert b["title"].startswith(prefix), b["title"]
        assert TicketingChannel.compute_ticket_fingerprint(a) == (
            TicketingChannel.compute_ticket_fingerprint(b)
        ), f"{name} {v1} vs {v2} should share a ticket fingerprint"


def test_eol_openssl_releases_collapse_at_one_host_port_today():
    a = _real_container_finding("openssl", "1.0.2k")
    b = _real_container_finding("openssl", "3.0.0")
    assert TicketingChannel.compute_ticket_fingerprint(a) == (
        TicketingChannel.compute_ticket_fingerprint(b)
    ), (
        "End-of-life OpenSSL releases at one host:port share a ticket "
        "fingerprint: Phase 178 normalisation policy, pinned as today's "
        "behaviour. Phase 272's identity policy owns any change."
    )


def test_name_bearing_container_titles_stay_distinct():
    base = "Container image uses quantum-vulnerable crypto library ("
    a = _finding(base + "libssl1.1@1.1.1w)")
    b = _finding(base + "libgcrypt20@1.8.5)")
    assert TicketingChannel.compute_ticket_fingerprint(a) != (
        TicketingChannel.compute_ticket_fingerprint(b)
    )


def test_compute_fingerprint_docstring_names_rekeyed_families():
    doc = TicketingChannel.compute_fingerprint.__doc__ or ""
    for prefix in _REKEYED_PREFIXES:
        assert prefix in doc, prefix
    assert "never fires on the ticket path" in doc
