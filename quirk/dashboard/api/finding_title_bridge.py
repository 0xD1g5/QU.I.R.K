"""Phase 202 (D-06): dashboard-title -> CLI-canonical-title translation.

**Why two vocabularies exist.** `quirk/dashboard/api/schemas.py:126-129` carries an explicit
"DO NOT UNIFY" comment: the dashboard's `_derive_findings()` (`quirk/dashboard/api/routes/scan.py`)
and the CLI pipeline's `evaluate_endpoints()` (`quirk/engine/findings_evaluator.py`) are two
independently-maintained generators for the same underlying endpoint conditions, each with its own
title wording, tuned for its own surface (operator console vs. client deliverable). This module does
NOT unify them, does NOT change either generator, and does NOT add any new narrative text (D-05).
It exists solely because `RemediationItemFingerprint` rows — and therefore every score-lift theme —
are written ONLY from the CLI vocabulary (`remediation_persist.py:254`, hashing
`evaluate_endpoints()` output). A per-finding storyline route that receives a dashboard title must
translate it to the CLI canonical title BEFORE it can look up a theme, or it will silently miss for
most classes.

**Why translation happens BEFORE `normalize_finding_title()`, not instead of it or after it.**
`compliance/__init__.py`'s `FINGERPRINT_TITLE_ALIASES` already contains the entry
`"Certificate expiring in "` -> `"Certificate expiring soon"` — a DASHBOARD-side prefix mapped to a
string that is itself NOT a CLI canonical title (the CLI's title for the same condition is
`"TLS certificate expiring within 30 days"`). Calling `normalize_finding_title()` on a dashboard
title before this module's translation would silently produce that wrong, non-CLI string and any
downstream fingerprint lookup would miss. This module's ledger keys are matched first; its output
(a genuine CLI title, or `None`) is the only thing that may be handed onward to
`normalize_finding_title()` / `compute_fingerprint()`.

**Re-verification method (not title-name similarity).** Every entry below was produced by reading
both generators' actual `if`/`elif` conditions and the endpoint field(s) each reads — not by
comparing how similar the two title strings look. Two titles naming the same general concept are
NOT sufficient for a `bridged` verdict if the two generators fire on different endpoint fields;
that mismatch means bridging them would attribute one condition's theme (and lift) to a different
condition, which is the T-202-01 failure this module exists to prevent. See
`tests/test_finding_title_bridge.py` for the full per-class evidence and
`202-01-SUMMARY.md` for the human-readable verification table.

**The gate, not this file, is the safeguard.** `tests/test_finding_title_bridge.py` regenerates
both generators' title-emission-site occurrence sets from installed source at test-run time (D-06)
— this module is dispositioned DATA the gate checks, not a hand-maintained list that IS the
safeguard. CLAUDE.md records five prior instances of a hand-maintained-list-as-safeguard failing
silently in this repo; this module does not add a sixth.

**Phase 211-04 (DENOM-04 residual): `SCORING_TITLE_DISPOSITIONS`, a second, independent axis.**
211-02 made `quirk/intelligence/evidence.py::_finding_targets` a THIRD consumer of this module (via
`canonical_cli_title`), which turns this module into a scoring input, not merely a remediation-theme
input. `SCORING_TITLE_DISPOSITIONS` below is dispositioned DATA for THAT axis, exactly as
`DASHBOARD_TITLE_BRIDGE` / `UNBRIDGED_DASHBOARD_TITLES` are dispositioned data for the remediation
axis — it is not itself the safeguard either. `tests/test_evidence_scoring_title_coverage.py` is
the gate: it regenerates, from installed source at run time, the exact set of CLI titles
`evidence.py`'s `_finding_targets` calls look up, and fails if that set and this dict's key set ever
diverge in either direction.
"""
from __future__ import annotations

from typing import Dict, Optional

# ---------------------------------------------------------------------------
# DASHBOARD_TITLE_BRIDGE
#
# Key: the literal dashboard title, or (for interpolated f-string titles) the
# literal PREFIX text up to the first `{`. Value: the CLI canonical title
# (verbatim, asserted present in quirk/engine/findings_evaluator.py by the
# gate).
#
# Each entry's comment cites both source line numbers as of this writing —
# 2026-09-12 — read at HEAD; the gate does not trust these numbers, only the
# titles/prefixes themselves.
#
# Includes the three verdict=identity rows (self-signed, untrusted-CA,
# undersized-RSA) as explicit self-mappings rather than relying on
# fall-through, so every dashboard emission site is visible to the gate as a
# dispositioned row, none by omission.
# ---------------------------------------------------------------------------
DASHBOARD_TITLE_BRIDGE: Dict[str, str] = {
    # scan.py:137-143 "Unencrypted HTTP service" fires on
    # `ep.protocol.upper() == "HTTP"`.
    # findings_evaluator.py:537-549 "Plaintext HTTP service detected" fires
    # on `proto == "HTTP"`. Same field (protocol), same comparison. bridged.
    "Unencrypted HTTP service": "Plaintext HTTP service detected",

    # Phase 236 D-01/D-20: two tiers on both surfaces, decided by
    # quirk.util.weak_crypto.is_max_legacy_tls / has_legacy_tls_versions_signal.
    # HIGH: finding_derivation.py (is_max_legacy_tls branch, title kept per D-05)
    # <-> findings_evaluator.py (_is_max_legacy_tls branch, HIGH).
    "Legacy TLS version: ": "Only legacy TLS versions offered (no TLS 1.2+)",
    # LOW: finding_derivation.py (has_legacy_tls_versions_signal and not max)
    # <-> findings_evaluator.py (_has_legacy_tls_versions elif, LOW).
    "Legacy TLS versions offered alongside TLS 1.2+": "Legacy TLS versions allowed (TLS 1.0/1.1)",

    # Phase 236 D-02 (XSURF-10): both fire on the SAME column,
    # tls_weak_ciphers_present (finding_derivation.py HIGH "Weak cipher suites
    # enabled" <-> findings_evaluator.py HIGH "Weak TLS cipher suites accepted").
    # The LOW "Legacy TLS cipher suites accepted" fires on the distinct
    # tls_legacy_suites_present column and is NOT bridged to it.
    "Weak cipher suites enabled": "Weak TLS cipher suites accepted",

    # scan.py:188-207 "Certificate expired" fires on
    # `days_to_expiry < 0` (from `ep.cert_not_after`).
    # findings_evaluator.py:586-608 "TLS certificate expired" fires on
    # `na < now_naive` (also from `cert_not_after`). Same field, same
    # comparison direction. bridged.
    "Certificate expired": "TLS certificate expired",

    # scan.py:208-222 "Certificate expiring in {days_to_expiry} day(s)"
    # fires on `0 <= days_to_expiry < 30`.
    # findings_evaluator.py:609-624 "TLS certificate expiring within 30
    # days" fires on `now_naive <= na < now_naive + timedelta(days=30)`.
    # Same field, same 30-day window. bridged.
    #
    # NOTE (ordering trap, see module docstring): do NOT confuse this
    # dashboard prefix with compliance/__init__.py's
    # FINGERPRINT_TITLE_ALIASES["Certificate expiring in "] ->
    # "Certificate expiring soon", which is a DIFFERENT alias table for a
    # DIFFERENT purpose (compliance-framework identity collapsing) and
    # "Certificate expiring soon" is NOT a CLI title. Translation via this
    # ledger must happen first; normalize_finding_title() must never be
    # applied to an un-translated dashboard title.
    "Certificate expiring in ": "TLS certificate expiring within 30 days",

    # Phase 238 D-20: finding_derivation.py and findings_evaluator.py both
    # fire "TLS certificate uses undersized RSA key" on the one shared
    # predicate quirk.util.weak_crypto.is_undersized_rsa (RSA / RSA-PSS,
    # int size, 0 < size < 2048). Byte-identical title, identical
    # condition. identity.
    "TLS certificate uses undersized RSA key": "TLS certificate uses undersized RSA key",

    # Phase 238 D-17/D-18/D-28 (DETECT-07): both pipelines fire on
    # quirk.util.weak_crypto.is_weak_signature_hash(cert_sig_alg), HIGH for a
    # CA-issued leaf and LOW for a self-signed one. Same title. identity.
    "TLS certificate uses a weak signature hash": "TLS certificate uses a weak signature hash",

    # Phase 236 D-04 (XSURF-11): finding_derivation.py fires on
    # `cert_pubkey_alg.upper() == "ECDSA" and cert_pubkey_size < 256`;
    # findings_evaluator.py fires on `cert_pubkey_alg == "ECDSA" and
    # cert_pubkey_size < 256`. Same title, same threshold. identity.
    "TLS certificate uses undersized ECDSA key": "TLS certificate uses undersized ECDSA key",

    # scan.py:263-286 "TLS certificate is self-signed" fires on
    # `issuer and subject and issuer == subject`.
    # findings_evaluator.py:634-652, byte-identical title and condition.
    # identity.
    "TLS certificate is self-signed": "TLS certificate is self-signed",

    # scan.py:287-307 "TLS certificate issued by untrusted CA" fires on
    # `issuer and subject and issuer != subject (implicit) and
    # _chain_verified(ep) is False`.
    # findings_evaluator.py:653-671, byte-identical title and condition.
    # identity.
    "TLS certificate issued by untrusted CA": "TLS certificate issued by untrusted CA",

    # scan.py JWKS verify-disabled ADVISORY row and findings_evaluator.py emit
    # the byte-identical title on the same service_detail marker. identity.
    "JWKS fetched with TLS certificate verification disabled": "JWKS fetched with TLS certificate verification disabled",

    # Phase 238 D-14/D-28: both pipelines emit INFO "mTLS required" on the
    # shared predicate findings_evaluator.mtls_required_variant (handshake
    # and post-handshake variants). Byte-identical title. identity.
    "mTLS required": "mTLS required",
}

# ---------------------------------------------------------------------------
# UNBRIDGED_DASHBOARD_TITLES
#
# Dashboard title/prefix -> one-sentence reason naming the specific
# divergence. A first-class declaration of a known limitation (D-07), not a
# TODO. `canonical_cli_title()` returns None for every key here.
# ---------------------------------------------------------------------------
UNBRIDGED_DASHBOARD_TITLES: Dict[str, str] = {
    # scan.py:309-331 fires on `cert_pubkey_alg` truthy and NOT starting
    # with "RSA", i.e. EVERY non-RSA public-key algorithm the CBOM
    # classifier (`classify_algorithm`/`quantum_safety_label`) marks
    # Vulnerable or At-Risk (DSA, DH, Ed25519, and ECDSA all included), with
    # ONE title regardless of key size.
    # findings_evaluator.py has algorithm-specific sites ONLY for RSA
    # (:676-715) and ECDSA (:716-753), and even restricted to the ECDSA
    # subset the CLI splits into two DIFFERENT titles by key-size threshold
    # (undersized vs quantum-vulnerable) where the dashboard emits one title
    # regardless of size. No CLI site covers DSA/DH/Ed25519 at all. No safe
    # 1:1 mapping exists at any granularity. Confirmed unbridged, matching
    # the plan's own "suspect unbridged" hypothesis.
    "Quantum-": (
        "Fires on any non-RSA cert_pubkey_alg the CBOM classifier scores "
        "Vulnerable/At-Risk (DSA, DH, Ed25519, ECDSA of 256+ bits, one "
        "title); ECDSA under 256 bits no longer reaches it (Phase 236 D-04: "
        "that row gets the HIGH 'TLS certificate uses undersized ECDSA key' "
        "on both surfaces). The remaining Quantum- finding is MEDIUM and "
        "therefore not score-moving; the CLI has no 1:1 equivalent."
    ),
}

# ---------------------------------------------------------------------------
# SEVERITY_DIVERGENCES (Phase 228 D-03 / D-04 / D-22; reshaped Phase 236 D-09)
#
# Key: a title prefix (matched longest-prefix against the titles on the
# divergent side) whose HIGH/CRITICAL findings exist on one surface only, or
# at a different severity, for the same host:port. The headline ceiling counts
# RAW severities, so each mismatch moves the headline between surfaces.
#
# Value (all fields required):
#   reason       one sentence naming both firing conditions;
#   todo         filename in .planning/todos/pending/ that owns the fix;
#   score_moving True when the divergence changes a headline score;
#   side         "dashboard_only" (the dashboard raises a HIGH/CRITICAL the
#                report does not) or "report_only" (the reverse). The key is a
#                title on THAT side;
#   residuals    {family: n}: for each tests/fixtures/divergence_rows.py family
#                that exhibits it, the EXACT number of residuals the entry
#                dispositions (Phase 256-04, D-23, replacing `families`). A
#                residual is matched on its own title and side; a surplus
#                residual in a listed family is undispositioned, and a count
#                that is not observed exactly makes the entry stale. The key is
#                (host, port, severity, canonical title), so a same-severity
#                title pair is two residuals, one per side.
#                A POPULATION_DIVERGENCES entry may cite `ledger` (an OPEN or
#                DEFERRED .planning/LEDGER.md row id) instead of `todo`.
#
# Each entry is filed and owned, not hidden: fixing a divergence means
# deleting its entry in the same change.
#
# This dict is a disposition, not the safeguard. The safeguard is
# tests/test_severity_divergence_behaviour.py: it RUNS both derivers on a
# fixture family per finding type, diffs the finding multisets per
# host:port:severity:title in both directions, requires every residual to be dispositioned
# here, and fails on a stale entry. Its fixture families are themselves
# checked at run time against the title sites extracted from source.
# ---------------------------------------------------------------------------
SEVERITY_DIVERGENCES: Dict[str, Dict[str, object]] = {
    # Dashboard-only identity findings (D-19: dispositioned, not fixed; which
    # surface is right is an open scoring question).
    "Kerberos weak etype: ": {
        "reason": (
            "Dashboard raises HIGH/CRITICAL from the etype severity in "
            "service_detail (_derive_identity_findings); the report composition "
            "has no Kerberos finding at all."
        ),
        "todo": "261115-kerberos-weak-etype-dashboard-only-score-divergence.md",
        "score_moving": True,
        "side": "dashboard_only",
        "residuals": {
            "kerberos_rc4": 1, "kerberos_des_crc": 1, "kerberos_des_md5": 1,
            "kerberos_aes128": 1, "kerberos_mixed": 2,
        },
    },
    "DNSSEC: ": {
        "reason": (
            "Dashboard raises variable-severity DNSSEC findings (NONE is HIGH) "
            "from _DNSSEC_WEAK_MAP; the report composition has no DNSSEC "
            "finding at all."
        ),
        "todo": "261115-dnssec-dashboard-only-score-divergence.md",
        "score_moving": True,
        "side": "dashboard_only",
        "residuals": {
            "dnssec_none": 1, "dnssec_rsasha1": 1, "dnssec_rsasha1_nsec3_sha1": 1,
            "dnssec_rsamd5": 1, "dnssec_dsa": 1, "dnssec_dsa_nsec3_sha1": 1,
            "dnssec_sha1_ds": 1, "dnssec_ds_mismatch": 1, "dnssec_rsasha1_ksk_zsk": 2,
        },
    },
    # Census extra (Phase 236-01): found by the behaviour gate, not previously
    # listed. HTTP row plus an MTLS_REQUIRED TLS row on the same host:port.
    "Unencrypted HTTP service": {
        "reason": (
            "Report _postprocess_findings downgrades 'Plaintext HTTP service "
            "detected' to INFO 'mTLS required' when a sibling TLS row on the "
            "same host:port has tls_blocker_reason MTLS_REQUIRED; the dashboard "
            "judges each row alone and keeps HIGH."
        ),
        "todo": "261115-http-mtls-pair-dashboard-only-score-divergence.md",
        "score_moving": True,
        "side": "dashboard_only",
        "residuals": {"http_on_tls_port_with_mtls_pair": 1, "http_on_tls_port": 1},
    },
    # Report-only counterpart of the entry above on the plain (no mTLS pair)
    # HTTP-on-TLS-port row: the same-severity title pair is a residual under
    # the canonical-title key (256-04, D-23). 256-08 deletes both.
    "HTTP on TLS-designated port": {
        "reason": (
            "Report emits HIGH 'HTTP on TLS-designated port' for an HTTP row on "
            "a TLS-designated port; the dashboard raises 'Unencrypted HTTP "
            "service' (canonical 'Plaintext HTTP service detected') for the same "
            "row, so the titles differ at one severity."
        ),
        "todo": "211-http-on-tls-designated-port-has-no-dashboard-equivalent.md",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"http_on_tls_port": 1},
    },
}

# ---------------------------------------------------------------------------
# POPULATION_DIVERGENCES (Phase 256-04, D-23)
#
# The population leg of tests/test_severity_divergence_behaviour.py diffs EVERY
# severity (coverage_gap excluded, D-16) between derive_dashboard_finding_items
# and derive_report_findings, keyed on (host, port, severity, canonical_title).
# A HIGH/CRITICAL residual is dispositioned in SEVERITY_DIVERGENCES above; this
# dict holds the BELOW-HIGH residuals only. Same shape as SEVERITY_DIVERGENCES,
# except that `todo` may be replaced by `ledger`: exactly one of
#   todo    filename in .planning/todos/pending/
#   ledger  an OPEN or DEFERRED row id in .planning/LEDGER.md
# is required. `residuals` is {family: n}, the exact number of residuals the
# entry dispositions in that family; a surplus residual or a stale count fails.
# Phase 256 is expected to end with this dict (and SEVERITY_DIVERGENCES) empty;
# an empty dict is valid and the gate's non-vacuity comes from its mutations.
# ---------------------------------------------------------------------------
POPULATION_DIVERGENCES: Dict[str, Dict[str, object]] = {
    "Quantum-vulnerable algorithm: ": {
        "reason": (
            "Dashboard raises one MEDIUM 'Quantum-vulnerable algorithm: <alg>' "
            "per non-RSA certificate key (ECDSA, Ed25519, Ed448, DSA, EC); the "
            "report names the same ECDSA key 'TLS certificate uses quantum- "
            "vulnerable ECDSA key' and has no finding for Ed25519, Ed448, DSA or "
            "EC leaves."
        ),
        "ledger": "261206-dashboard-ed25519-cert-medium-no-cli-counterpart",
        "score_moving": False,
        "side": "dashboard_only",
        "residuals": {
            "legacy_max_tls10": 1, "legacy_max_sslv3": 1,
            "legacy_offered_with_tls12": 1, "weak_cipher": 1, "cert_expired": 1,
            "cert_near_expiry": 1, "tls_untrusted_ca": 1, "tls_self_signed": 1,
            "legacy_inconsistent_max": 1, "legacy_supported_only": 1, "ecdsa_256": 1,
            "cert_sha1_leaf": 1, "cert_sha1_self_signed": 1, "tls_legacy_suites": 1,
            "ed25519_leaf": 1, "ed448_leaf": 1, "dsa_leaf": 1, "ec_leaf": 1,
        },
    },
    "TLS certificate uses quantum-vulnerable ": {
        "reason": (
            "Report raises MEDIUM 'TLS certificate uses quantum-vulnerable "
            "RSA/ECDSA key' that the dashboard does not derive for RSA, and "
            "derives under a different title for ECDSA."
        ),
        "ledger": "261116-report-only-medium-low-population-gap",
        "score_moving": False,
        "side": "report_only",
        "residuals": {
            "legacy_max_tls10": 1, "legacy_max_sslv3": 1,
            "legacy_offered_with_tls12": 1, "weak_cipher": 1, "cert_expired": 1,
            "cert_near_expiry": 1, "tls_untrusted_ca": 1, "tls_self_signed": 1,
            "legacy_inconsistent_max": 1, "legacy_supported_only": 1, "ecdsa_256": 1,
            "rsa_2048": 1, "cert_sha1_leaf": 1, "cert_sha1_self_signed": 1,
            "rsa_size_0": 1, "tls_legacy_suites": 1,
        },
    },
    "Legacy TLS cipher suites accepted": {
        "reason": (
            "Report raises LOW 'Legacy TLS cipher suites accepted'; the dashboard "
            "has no LOW legacy-suite finding."
        ),
        "ledger": "261116-report-only-medium-low-population-gap",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"tls_legacy_suites": 1},
    },
    "SSH quantum planning advisory": {
        "reason": (
            "Report raises an INFO SSH quantum planning advisory for classical "
            "key exchange; the dashboard raises none."
        ),
        "ledger": "261116-report-only-medium-low-population-gap",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"ssh_classical_kex": 1},
    },
    "Unknown open service": {
        "reason": (
            "Report raises MEDIUM 'Unknown open service' for an unclassified open "
            "port; the dashboard raises none."
        ),
        "ledger": "261116-report-only-medium-low-population-gap",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"unknown_open_service": 1},
    },
    "DNSSEC: NSEC": {
        "reason": (
            "Dashboard raises MEDIUM 'DNSSEC: NSEC' from _DNSSEC_WEAK_MAP (zone "
            "walking); the report composition has no DNSSEC finding at all."
        ),
        "todo": "261115-dnssec-dashboard-only-score-divergence.md",
        "score_moving": False,
        "side": "dashboard_only",
        "residuals": {"dnssec_nsec": 1},
    },
    "Informational protocol observation": {
        "reason": (
            "Report turns every errored, post-handshake-blocked or CLOSED-port "
            "row into an INFO 'Informational protocol observation' (CLOSED-port "
            "rows are also named in ledger 261116-report-only-medium-low- "
            "population-gap); the dashboard derives no finding from an errored or "
            "closed row."
        ),
        "todo": "261116-errored-tls-http-rows-absent-from-dashboard-findings.md",
        "score_moving": False,
        "side": "report_only",
        "residuals": {
            "container_scan_error": 1, "tls_scan_error_with_fields": 1,
            "http_scan_error": 1, "kerberos_scan_error": 1, "dnssec_scan_error": 1,
            "smime_scan_error": 1, "adcs_scan_error": 1,
            "tls_post_handshake_expired": 1, "closed_port_row": 1,
        },
    },
    "TLS handshake blocked assessment": {
        "reason": (
            "Report raises MEDIUM 'TLS handshake blocked assessment' for a "
            "handshake-failed row; the dashboard derives nothing from an errored "
            "row."
        ),
        "todo": "261116-errored-tls-http-rows-absent-from-dashboard-findings.md",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"tls_handshake_failed": 1},
    },
    "Source scan incomplete": {
        "reason": (
            "Report raises an INFO 'Source scan incomplete for <repo>' for a "
            "source row with a scan error; the dashboard derives nothing from an "
            "errored row."
        ),
        "todo": "261116-errored-tls-http-rows-absent-from-dashboard-findings.md",
        "score_moving": False,
        "side": "report_only",
        "residuals": {"source_scan_error": 1},
    },
}

# ---------------------------------------------------------------------------
# BRIDGE_REACHABILITY (Task 3 / D-08 / D-09)
#
# CLI title (a DASHBOARD_TITLE_BRIDGE value) -> reachability classification:
#   "specific"      -- appears in some slug's REMEDIATION_CONSTITUENCY
#                       "fingerprint" tuple; can reach a specific theme.
#   "catchall-only" -- not in any fingerprint tuple, but the dashboard
#                       finding's severity is HIGH/CRITICAL (and its category
#                       is not score-neutral), so it can only
#                       ever constitute the "high-impact-findings" severity
#                       catch-all (D-09: this IS rendered when it is the
#                       finding's only theme).
#   "unreachable"   -- neither: constitutes no theme at all (honest A1).
#
# This is the DISPOSITIONED expectation. tests/test_finding_title_bridge.py
# RECOMPUTES the same classification from REMEDIATION_CONSTITUENCY plus each
# dashboard site's literal severity at test-run time and fails on any
# disagreement -- this dict is not itself the safeguard.
# ---------------------------------------------------------------------------
BRIDGE_REACHABILITY: Dict[str, str] = {
    # In "plaintext-http-exposure" fingerprint tuple (remediation.py:81).
    "Plaintext HTTP service detected": "specific",
    # In "legacy-tls-versions" fingerprint tuple (remediation.py:97).
    "Legacy TLS versions allowed (TLS 1.0/1.1)": "specific",
    # Phase 236 D-01: HIGH tier, in the same "legacy-tls-versions" tuple.
    "Only legacy TLS versions offered (no TLS 1.2+)": "specific",
    # Phase 236 D-02: HIGH, in the "legacy-tls-versions" fingerprint tuple.
    "Weak TLS cipher suites accepted": "specific",
    # In "expired-certificates" fingerprint tuple (remediation.py:88).
    "TLS certificate expired": "specific",
    # In "near-expiry-certificates" fingerprint tuple (remediation.py:91).
    "TLS certificate expiring within 30 days": "specific",
    # In "self-signed-certificates" fingerprint tuple (remediation.py:93).
    "TLS certificate is self-signed": "specific",
    # NOT in any fingerprint tuple. Dashboard severity is HIGH
    # (scan.py:240-241) -> constitutes the "high-impact-findings" severity
    # catch-all as its ONLY theme (D-09).
    "TLS certificate uses undersized RSA key": "catchall-only",
    # Phase 236 D-04: HIGH, in no fingerprint tuple (like undersized RSA) ->
    # constitutes the "high-impact-findings" catch-all only.
    "TLS certificate uses undersized ECDSA key": "catchall-only",
    # Phase 238 D-28: HIGH on a CA-issued leaf, in no fingerprint tuple ->
    # constitutes the "high-impact-findings" catch-all only.
    "TLS certificate uses a weak signature hash": "catchall-only",
    # NOT in any fingerprint tuple. Dashboard severity is MEDIUM
    # (scan.py:292-293), below the HIGH/CRITICAL catch-all threshold ->
    # constitutes no theme at all.
    "TLS certificate issued by untrusted CA": "unreachable",
    # NOT in any fingerprint tuple. Dashboard severity is HIGH, but the
    # category is config_advisory, which is score-neutral (D-25) and never
    # constitutes the high-impact-findings catch-all -> no theme at all.
    "JWKS fetched with TLS certificate verification disabled": "unreachable",
    # Phase 238 D-28: INFO, in no fingerprint tuple, below the HIGH/CRITICAL
    # catch-all threshold -> constitutes no theme at all.
    "mTLS required": "unreachable",
}


def canonical_cli_title(dashboard_title: str) -> Optional[str]:
    """Translate a dashboard finding title to its CLI canonical title.

    Longest-prefix-first matching against `DASHBOARD_TITLE_BRIDGE`, mirroring
    `quirk.compliance.normalize_finding_title`'s
    `sorted(table, key=len, reverse=True)` idiom so the two behave
    consistently. Returns the CLI title on a hit; returns **None** for any
    key present in `UNBRIDGED_DASHBOARD_TITLES` or for anything unrecognised.
    Never returns the input title as a fallback -- a guess here becomes a
    confidently wrong theme downstream, which D-06/D-07 treat as worse than
    honest absence.
    """
    for prefix in sorted(DASHBOARD_TITLE_BRIDGE, key=len, reverse=True):
        if dashboard_title.startswith(prefix):
            return DASHBOARD_TITLE_BRIDGE[prefix]
    return None


# ---------------------------------------------------------------------------
# SCORING_TITLE_DISPOSITIONS (Phase 211-04, DENOM-04 residual)
#
# Key: a CLI-canonical title that quirk/intelligence/evidence.py's
# `_finding_targets(finding_list, "<title>")` looks up for a SCORING-CRITICAL
# counter (i.e. one that feeds quirk/intelligence/scoring.py, not merely a
# remediation theme). Value: one of three verdicts, each defined here and
# nowhere else:
#
#   "bridged"                       -- a DASHBOARD_TITLE_BRIDGE entry maps a
#                                       dashboard title to this CLI title, so
#                                       both pipelines produce the same
#                                       counter value via canonical_cli_title
#                                       (211-02).
#   "endpoint-derived"               -- the counter this title feeds does NOT
#                                       depend on the finding-title vocabulary
#                                       for its actual value: either the
#                                       counter is computed straight from
#                                       endpoint fields (the shape 211-03
#                                       applied to legacy_tls_count), or —
#                                       as measured live for "mTLS required"
#                                       below — every finding that could ever
#                                       carry this title corresponds to an
#                                       endpoint object that is ALSO counted
#                                       directly by evidence.py's own
#                                       endpoint-field loop, so the
#                                       finding-title match is a strict,
#                                       always-redundant subset that never
#                                       changes the counter's value. No
#                                       bridge entry is needed either way.
#   "unbridgeable-latent-divergence" -- no dashboard emission site exists for
#                                       this CLI title, and none can safely
#                                       be added (schemas.py:126-129's "DO NOT
#                                       UNIFY"). The dashboard pipeline is
#                                       therefore structurally 0 for this
#                                       counter regardless of the estate. The
#                                       entry MUST name the affected counter,
#                                       the scoring category and weight it
#                                       reaches, and the estate condition
#                                       under which the divergence becomes
#                                       non-zero. Tracked as a todo, not
#                                       silently accepted.
#
# `tests/test_evidence_scoring_title_coverage.py` is the gate that keeps this
# dict honest: it regenerates the true occurrence set of
# `_finding_targets(...)` literal-string call sites from installed source at
# run time and asserts EXACT set equality against this dict's keys (no gaps,
# no extras), plus that every "bridged" value appears in
# DASHBOARD_TITLE_BRIDGE.values() and every key (any verdict) still appears
# in the run-time-extracted CLI title vocabulary.
# ---------------------------------------------------------------------------
SCORING_TITLE_DISPOSITIONS: Dict[str, str] = {
    # evidence.py's _finding_targets(finding_list, "Plaintext HTTP service
    # detected") feeds plaintext_http_count -> scoring.py's Hygiene category
    # ("Plaintext HTTP exposure", weight hygiene_plaintext_http_ratio=18.0).
    # Bridged from the dashboard's "Unencrypted HTTP service" via
    # DASHBOARD_TITLE_BRIDGE (fixed in 211-02, commit 127913ca). Both
    # pipelines now produce the same counter value for the same endpoint
    # condition.
    "Plaintext HTTP service detected": "bridged",

    # evidence.py's _finding_targets(finding_list, "mTLS required") feeds
    # (unions into) mtls_present_count -> scoring.py's Identity category
    # ("mTLS enforcement signals", weight identity_mtls_ratio_bonus, a BONUS
    # term). Measured live (211-04, two probe scenarios against the real
    # evaluate_endpoints()/build_evidence_summary() functions, not asserted
    # by inspection):
    #   (a) a lone TLS endpoint with tls_blocker_reason="MTLS_REQUIRED" and
    #       no finding at all -> mtls_present_count == 1, entirely via
    #       evidence.py's endpoint-field loop (mtls_targets.add((host,
    #       port)) on blocker == "MTLS_REQUIRED"), unioned with ZERO
    #       finding-title matches.
    #   (b) a two-endpoint-object pair sharing one host:port (one classified
    #       HTTP -- the object that produces the initiating "Plaintext HTTP
    #       service detected" finding -- one classified TLS with
    #       tls_blocker_reason="MTLS_REQUIRED" -- the object
    #       findings_evaluator._postprocess_findings' ep_map lookup resolves
    #       to and upgrades the finding to title "mTLS required") ->
    #       mtls_present_count == 1 again, and STILL fully accounted for by
    #       evidence.py's endpoint-field loop alone, because that TLS/blocked
    #       endpoint object is itself iterated by evidence.py's own loop
    #       over the full endpoint list (evidence.py does not dedupe by
    #       host:port the way ep_map does) -- the same (host, port) pair the
    #       "mTLS required" finding would also contribute is therefore
    #       ALWAYS already present in mtls_targets before the `|=` union
    #       runs. The finding-title match is provably redundant, not merely
    #       coincidentally so: any endpoint object whose fields make
    #       findings_evaluator emit "mTLS required" necessarily has
    #       tls_blocker_reason == "MTLS_REQUIRED" on itself, which is exactly
    #       evidence.py's own direct-count condition. No dashboard bridge
    #       entry is needed because the dashboard pipeline reaches the
    #       correct value through the shared endpoint-field loop alone --
    #       both pipelines call the same build_evidence_summary().
    "mTLS required": "endpoint-derived",

    # evidence.py's _finding_targets(finding_list, "HTTP on TLS-designated
    # port") feeds http_on_tls_port_count -> scoring.py's Hygiene category
    # ("HTTP on TLS-designated ports", scoring.py:493, weight
    # hygiene_http_on_tls_ratio=16.0). No dashboard emission site exists for
    # this condition (confirmed: no "title=" construct anywhere in
    # quirk/dashboard/api/routes/scan.py matches "TLS-design" or
    # "designated"), and schemas.py:126-129's "DO NOT UNIFY" forbids adding
    # one by unification. The dashboard pipeline is therefore structurally 0
    # for this counter regardless of the estate -- a LATENT divergence, not
    # an active one, because it also measured 0 on the reference estate
    # (identical live report/dashboard numbers happened to coincide, not
    # because the counter is correct on the dashboard side). Becomes
    # non-zero the moment plaintext HTTP is observed on a port in the
    # TLS-designated set (WELL_KNOWN_TLS_PORTS unioned with the operator's
    # config_template.yaml `tls_designated_ports` override). Tracked at
    # .planning/todos/pending/211-http-on-tls-designated-port-has-no-dashboard-equivalent.md
    # -- see that file for the full estate condition, fix shapes and
    # tag-blocking verdict.
    "HTTP on TLS-designated port": "unbridgeable-latent-divergence",
}
