"""Phase 98 — Shared executive content model (D-03 / EXEC-01..04, TRANS-01..03).

Single seam between scoring/findings data and the CLI/HTML report surfaces.
Both build_exec_markdown (executive.py) and render_html_report (html_renderer.py)
consume one ExecContent instance; neither re-derives content from raw inputs.

D-01: Deterministic rule-based composition — no LLM, fully offline.
D-02: top_risks from static ALGO_IMPACT_MAP (crypto class → impact sentences).
D-03: Shared content object — renderers format, never generate content.
D-04: Within-bucket roadmap ordering: high-impact/low-effort first.
D-05: Effort/impact from static EFFORT_IMPACT_MAP keyed on title keyword.
D-06: _check_congruence() raises ReportCongruenceError before any file I/O.

Phase 99 — Per-finding context (CTX-01 / CTX-02):
D-01/Phase99: ALGO_IMPACT_MAP extended to 3-tuple adding quantum_risk_sentence.
D-04/Phase99: REMEDIATION_CATALOG added — same key set, weakness-specific copy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Union

# ---------------------------------------------------------------------------
# Dataclasses — plain @dataclass (mutable build-time objects, per PATTERNS.md)
# ---------------------------------------------------------------------------


@dataclass
class RiskItem:
    """One row in the Priority Business Risks list (EXEC-02 / D-02)."""

    risk_label: str       # e.g. "Harvest-now-decrypt-later exposure"
    impact_sentence: str  # e.g. "adversaries may already be archiving..."
    severity: str         # "CRITICAL" | "HIGH" | "MEDIUM"


@dataclass
class RoadmapItem:
    """Roadmap item with D-05 effort/impact metadata injected (EXEC-03).

    Phase 98 extends the raw roadmap dict with effort/impact bands and a
    priority_score used for within-bucket ordering (D-04).
    """

    phase: str              # "NOW" | "NEXT" | "LATER"
    title: str
    why: str
    owner_placeholder: str
    timeframe: str
    effort: str             # "LOW" | "MEDIUM" | "HIGH"
    impact: str             # "HIGH" | "MEDIUM" | "LOW"
    priority_score: float   # IMPACT_RANK * (4 - EFFORT_RANK) — higher is better

    # Phase 201 Plan 05 (LIFT-01/02): advisory-only forward-projection lift for
    # this item, populated by writer.py/executive.py from
    # quirk.intelligence.score_lift.compute_item_lifts and carried through by
    # _enrich_roadmap_item(). `None` is honest absence — an unmodelable item
    # (no evidence-delta mutator) or an unassessed scan — and must never
    # render as 0. Appended LAST with a default so every pre-201
    # RoadmapItem(...) construction in the test suite keeps building
    # unmodified (RESEARCH Pitfall 11 — all 8 fields above are non-defaulted).
    score_lift: Optional[float] = None


# Phase 257 SCORE-15 D-13: the one disclosure sentence every report surface
# (HTML, DOCX, executive Markdown) prints when ExecContent.liveness_privilege_fallback
# is true. Static text: no scan-derived value is interpolated into it.
LIVENESS_PRIVILEGE_FALLBACK_LINE: str = (
    "Liveness pre-pass ran as a TCP connect sweep: no raw-socket privilege"
)


@dataclass
class ExecContent:
    """Single structured content object consumed by both renderers (D-03).

    Built once by build_exec_content(); renderers receive this instance and
    format its fields — they do not re-derive content from raw score/findings.
    """

    # EXEC-01: narrative
    narrative_lead: str            # band-specific opening sentence
    narrative_drivers: List[str]   # score driver clauses from score_raw["drivers"]

    # EXEC-02: top risks (D-02 static map)
    top_risks: List[RiskItem]

    # EXEC-03: roadmap with effort/impact, sorted within each bucket (D-04/D-05)
    roadmap_items: List[RoadmapItem]

    # TRANS-01 / D-07: score transparency — pass-through from score_raw
    score_total: Optional[int]
    score_band: str
    subscores: Dict[str, Any]   # {hygiene, modern_tls, identity_trust, agility_signals, data_at_rest, data_in_motion}
    # Rollup numerator. Phase 257 SCORE-24 prep (RESEARCH F2, Q2): the scorer's
    # `rollup_sum` (contribution sum, may be fractional) when the score dict
    # carries it; otherwise sum(subscores.values()), 0 when subscores is empty.
    raw_sum: Union[int, float]

    # TRANS-03 / D-06: severity counts computed once; feeds congruence guard + both renderers
    sev_counts: Dict[str, int]  # {"CRITICAL": n, "HIGH": n, ...}

    # Phase 184.4 D-09 / WR-01: structured cap-reason sentence produced by
    # quirk.severity_bands.cap_reason() inside compute_readiness_score().
    # `None` means the band was NOT capped — every renderer treats falsy as
    # "render nothing", so absence is the uncapped signal, not an error.
    #
    # WR-01: this field exists so `rating_cap_reason` stops being the ONE
    # score-derived value that bypassed this dataclass. It previously reached
    # six renderer call sites as six independent `.get("rating_cap_reason")`
    # reads off three different dicts (`score_raw`, writer.py's compat `score`
    # dict, and a bespoke `render_docx_report` keyword) — each one a place a
    # refactor could silently drop the key while every test still passed.
    # `build_exec_content()` now performs the ONLY read of
    # `score_raw["rating_cap_reason"]` in the codebase; writer.py's compat
    # dict is fed FROM here rather than re-deriving from score_raw, so the
    # scorecard/intelligence-JSON surfaces stay downstream of this one value.
    # Defaulted so every pre-existing ExecContent(...) construction in the
    # test suite keeps working unmodified.
    rating_cap_reason: Optional[str] = None

    # Phase 188 SCORE-06 / plan 188-03: coverage-disclosure seam. `domains_assessed`/
    # `domains_total`/`score_divisor`/`coverage_disclosure`/`scoring_version` are all
    # pass-through reads of the SAME keys plan 188-01 added to score_raw — this model
    # performs the ONLY extraction, mirroring `rating_cap_reason`'s WR-01 precedent
    # above. Renderers read these fields verbatim; they never recompute the disclosure
    # sentence or the divisor arithmetic themselves. Defaulted so every pre-188
    # ExecContent(...) construction in the test suite keeps building unmodified.
    domains_assessed: int = 0
    domains_total: int = 0
    score_divisor: Optional[float] = None
    coverage_disclosure: str = ""
    scoring_version: Optional[str] = None

    # Phase 257 SCORE-24 prep (RESEARCH F2, Open Questions (RESOLVED) Q2):
    # pass-through of the scorer's structured rollup keys. `computed_score` is
    # the pre-ceiling int, `rollup_sum` the contribution sum it was divided
    # from. None for a score dict saved before Phase 257; renderers then fall
    # back to the subscore arithmetic (rollup_computed_score()).
    computed_score: Optional[int] = None
    rollup_sum: Optional[float] = None

    # Phase 128 D-08: hardware advisory — populated by writer.py from HardwareDevice rows
    # Advisory-only; never routed through _build_finding() / findings_evaluator.py (D-08 DISPOSITION).
    hardware_devices: List[dict] = field(default_factory=list)

    # Phase 156 D-11/HWLC-10: advisory-only hardware lifecycle drift events, populated by
    # writer.py from HardwareDriftEvent rows; never routed through _build_finding() /
    # findings_evaluator.py; carries no `severity` key by design (D-06).
    hardware_drift_events: List[dict] = field(default_factory=list)

    # Phase 146 D-08/D-09: undetermined-host disclosure (DISC-07). Populated by writer.py's
    # _compute_undetermined_hosts() from the in-memory endpoints list — no DB query. Breakdown
    # keys are "discovery_exception" (Phase 144 discovery-batch errors — CR-01: deliberately
    # distinct from _wrapped_phase()'s generic "exception" category used by every other
    # scanner stage) and "liveness_skip" (Phase 145 no-response-to-liveness-pre-pass rows).
    # Defaults keep every pre-existing ExecContent(...) construction in the test suite
    # working unmodified.
    undetermined_hosts_count: int = 0
    undetermined_hosts_breakdown: Dict[str, int] = field(default_factory=dict)

    # Phase 257 SCORE-15 D-13 (RESEARCH F8): true when the scan persisted a
    # `privilege_fallback` ADVISORY row (the liveness pre-pass ran as a TCP
    # connect sweep because raw-socket privilege was not confirmed). Set by
    # writer.py's _compute_liveness_privilege_fallback() beside the undetermined
    # count. Deliberately NOT a breakdown key: the row's host is the sentinel
    # `liveness-prepass`, not a target, so it must not count as an undetermined
    # host. Every surface renders LIVENESS_PRIVILEGE_FALLBACK_LINE when true, so
    # the limitation is never console-only (T-145-05) now that the row no longer
    # becomes a finding (257-01).
    liveness_privilege_fallback: bool = False

    # Phase 157 HWLC-18 / D-01, D-04, D-05: advisory-only forward-looking EOL/tier
    # forecast, populated by writer.py from the already-projected `hardware_devices`
    # rows. Forward-only — never derived from drift-event history; never routed
    # through the findings chokepoint and carries no severity key, matching the
    # drift field's own contract.
    eol_forecast: dict = field(default_factory=dict)

    # Phase 161 HWLC-19: advisory-only, vendor-scoped PQC status trend events;
    # populated by writer.py from `VendorPqcTrendEvent` rows; never routed
    # through `_build_finding()` / findings_evaluator.py; deliberately carries
    # no `severity`, `host`, or `port` key because the source rows are
    # vendor-scoped, not device-scoped.
    vendor_pqc_trends: List[dict] = field(default_factory=list)

    # Phase 181 Plan 05 (SURF-02): advisory-only per-deadline remediation
    # burndown, populated by writer.py's _load_closure_burndown() from a
    # single `compute_burndown()` read; never routed through
    # `_build_finding()` / findings_evaluator.py. Deliberately carries no
    # `severity`, `host`, or `port` key — a payload with no severity
    # structurally cannot enter the findings chokepoint that feeds scoring;
    # the absent key is the mechanism, not decoration. Buckets are
    # per-deadline and overlap by design (D-36); there is no aggregate
    # total anywhere in this field.
    burndown: dict = field(default_factory=dict)

    # Phase 181 Plan 05 (SURF-02): advisory-only closure-refusal disclosure,
    # populated by writer.py's _closure_refusal_from_counters() from the
    # pipeline's already-computed `closure_counters` — never from a second
    # comparability evaluation (writer.py never calls `scans_are_comparable`
    # or `compute_closure`). Never routed through `_build_finding()` /
    # findings_evaluator.py; deliberately carries no `severity`, `host`, or
    # `port` key, matching `burndown`'s contract above. An EMPTY dict means
    # closure WAS computed — it does NOT mean "unknown" or "not yet run".
    closure_refusal: dict = field(default_factory=dict)

    # Phase 191 Plan 04 (SPKI-02, D-02): advisory-only key-reuse cluster
    # disclosure, populated by writer.py's _load_key_reuse() from a single
    # `compute_key_reuse_clusters()` read. Never routed through
    # `_build_finding()` / findings_evaluator.py; deliberately carries no
    # top-level `severity`, `host`, or `port` key, matching `burndown`'s and
    # `closure_refusal`'s contract above — the absent key is the structural
    # mechanism that keeps this out of the findings chokepoint, not
    # decoration.
    key_reuse: dict = field(default_factory=dict)

    # Phase 192 Plan 07 (OBS-02, D-13/D-15): scan-phase coverage disclosure,
    # populated by writer.py's `load_scan_coverage()` from a single
    # `ScanPhaseRecord` read. Never routed through `_build_finding()` /
    # findings_evaluator.py; deliberately carries no top-level `severity`,
    # `host`, or `port` key, matching `key_reuse`'s contract above — the
    # absent key is the structural mechanism that keeps this out of the
    # findings chokepoint, not decoration. An empty dict here means the
    # loader has not run yet (backward-compat default); the loaded payload
    # itself distinguishes "not recorded" (pre-v5.21 scan) from "recorded,
    # zero phases" via its own `recorded` flag — see `quirk/reports/coverage.py`.
    coverage: dict = field(default_factory=dict)

    # Phase 201 Plan 05 (LIFT-03): advisory-only aggregate forward-projection —
    # the readiness score if every modelable roadmap item were resolved.
    # Populated by writer.py/executive.py from
    # quirk.intelligence.score_lift.compute_projected_score, passed into
    # build_exec_content() as a keyword. This is a SIMULATION and never
    # affects score_total; `None` means no projection is available (e.g. an
    # unassessed scan) and every renderer must render nothing in that case,
    # never a fabricated number. Appended LAST with a default so every
    # pre-201 ExecContent(...) construction in the test suite keeps building
    # unmodified.
    projected_score: Optional[float] = None


# ---------------------------------------------------------------------------
# D-04: Ordering dicts for within-bucket priority sort
# ---------------------------------------------------------------------------

# D-04 / EXEC-03: impact and effort rank values for within-bucket priority scoring.
# priority_score = IMPACT_RANK[impact] * (4 - EFFORT_RANK[effort])
# High impact × low effort → largest score → sorted first.
EFFORT_RANK: Dict[str, int] = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}
IMPACT_RANK: Dict[str, int] = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}

# ---------------------------------------------------------------------------
# D-02: Algorithm-class → impact-band static map (EXEC-02)
# Phase 99 D-01/CTX-01: extended to 3-tuple — (risk_label, impact_sentence, quantum_risk_sentence).
# All quantum_risk_sentence values are verbatim from 99-UI-SPEC.md §Copywriting Contract.
# ---------------------------------------------------------------------------

# Keyed on crypto class keyword (matches against finding severity ≥ MEDIUM).
# Tuple: (risk_label, impact_sentence, quantum_risk_sentence)
# Index [0] and [1] are UNCHANGED from Phase 98; index [2] is Phase 99 addition.
ALGO_IMPACT_MAP: Dict[str, tuple[str, str, str]] = {
    # D-02 / EXEC-02: harvest-now-decrypt-later for asymmetric algorithms
    "RSA": (
        "Harvest-now-decrypt-later exposure",
        "adversaries may already be archiving encrypted traffic for future decryption.",
        "RSA key material is vulnerable to Shor's algorithm — a sufficiently powerful"
        " quantum computer can factor the modulus and recover the private key, breaking"
        " both confidentiality and non-repudiation.",
    ),
    "ECC": (
        "Harvest-now-decrypt-later exposure",
        "adversaries may already be archiving encrypted traffic for future decryption.",
        "Elliptic-curve key material is vulnerable to Shor's algorithm — quantum computers"
        " can solve the discrete logarithm problem and recover the private key, compromising"
        " authentication and forward secrecy.",
    ),
    "ECDSA": (
        "Harvest-now-decrypt-later exposure",
        "adversaries may already be archiving encrypted traffic for future decryption.",
        "Elliptic-curve key material is vulnerable to Shor's algorithm — quantum computers"
        " can solve the discrete logarithm problem and recover the private key, compromising"
        " authentication and forward secrecy.",
    ),
    "DH": (
        "Harvest-now-decrypt-later exposure",
        "adversaries may already be archiving encrypted traffic for future decryption.",
        "Diffie–Hellman key exchange is vulnerable to Shor's algorithm — a quantum"
        " adversary can solve the discrete log problem on recorded sessions, retroactively"
        " decrypting captured traffic.",
    ),
    "DSA": (
        "Harvest-now-decrypt-later exposure",
        "adversaries may already be archiving encrypted traffic for future decryption.",
        "DSA signatures rely on the discrete logarithm problem, which Shor's algorithm"
        " breaks — a quantum attacker can forge signatures and impersonate the signing entity.",
    ),
    # D-02 / EXEC-02: weak hashing
    "WEAK_HASH": (
        "Integrity risk",
        "weak hashing algorithms undermine tamper-evidence guarantees.",
        "MD5 collision resistance is already broken classically; quantum speedups (Grover's"
        " algorithm) further halve the effective security margin, making collision attacks"
        " feasible with modest resources.",
    ),
    "MD5": (
        "Integrity risk",
        "weak hashing algorithms undermine tamper-evidence guarantees.",
        "MD5 collision resistance is already broken classically; quantum speedups (Grover's"
        " algorithm) further halve the effective security margin, making collision attacks"
        " feasible with modest resources.",
    ),
    "SHA1": (
        "Integrity risk",
        "weak hashing algorithms undermine tamper-evidence guarantees.",
        "SHA-1 collision resistance is broken classically; Grover's algorithm halves the"
        " quantum bit-security to ~40 bits, making pre-image and collision attacks practical"
        " for state-level adversaries.",
    ),
    "SHA-1": (
        "Integrity risk",
        "weak hashing algorithms undermine tamper-evidence guarantees.",
        "SHA-1 collision resistance is broken classically; Grover's algorithm halves the"
        " quantum bit-security to ~40 bits, making pre-image and collision attacks practical"
        " for state-level adversaries.",
    ),
    # D-02 / EXEC-02: weak key exchange / authentication
    "WEAK_KEY_EXCHANGE": (
        "Authentication exposure",
        "weak key exchange allows credential interception.",
        "Export-grade and short-parameter key exchange can be broken in real time by a"
        " classical adversary today; quantum acceleration makes recovery of session keys"
        " trivially fast.",
    ),
    "DHE_EXPORT": (
        "Authentication exposure",
        "weak key exchange allows credential interception.",
        "Export-grade and short-parameter key exchange can be broken in real time by a"
        " classical adversary today; quantum acceleration makes recovery of session keys"
        " trivially fast.",
    ),
    "RC4": (
        "Authentication exposure",
        "weak key exchange allows credential interception.",
        "RC4 stream cipher is cryptographically broken classically; even without quantum"
        " acceleration it provides no meaningful confidentiality — remediation is overdue.",
    ),
    "3DES": (
        "Authentication exposure",
        "weak key exchange allows credential interception.",
        "Triple-DES and DES use 56–168-bit key lengths that Grover's algorithm reduces"
        " to at most 84 effective bits — insufficient for any security boundary beyond 2030.",
    ),
    "DES": (
        "Authentication exposure",
        "weak key exchange allows credential interception.",
        "Triple-DES and DES use 56–168-bit key lengths that Grover's algorithm reduces"
        " to at most 84 effective bits — insufficient for any security boundary beyond 2030.",
    ),
    # Phase 99 CTX-03: code-signing expiry — new keys (D-07/D-08)
    # quantum_risk_sentence verbatim from 99-UI-SPEC.md §Copywriting Contract.
    "CODESIGN_EXPIRY": (
        "Supply-chain trust failure",
        "expired code-signing certificate breaks software verification chains.",
        "An expired code-signing certificate breaks the trust chain — any software signed"
        " by this certificate can no longer be verified as authentic, enabling supply-chain"
        " attacks or silent malware delivery.",
    ),
    "CODESIGN_APPROACHING_EXPIRY": (
        "Imminent supply-chain risk",
        "code-signing certificate nearing expiry risks blocking deployments.",
        "A code-signing certificate expiring within 90 days creates operational risk —"
        " if not renewed before expiry, software signed by this certificate will fail"
        " verification, blocking deployments and breaking trust.",
    ),
}

# Phase 99 CTX-01: fallback quantum_risk sentence for findings with no crypto-class match.
# Verbatim from 99-UI-SPEC.md §Field Name Contract default-fallback string.
FALLBACK_QUANTUM_RISK: str = (
    "This cryptographic weakness reduces the security margin against quantum-capable"
    " adversaries. Migrate to NIST-approved post-quantum algorithms per NIST IR 8547."
)

# Phase 279 D-08/D-18: the class that goes with each quantum_risk sentence. It is read
# together with the sentence (``quantum_risk_for``), never looked up from a title or from the
# sentence by a consumer. Same key set as ALGO_IMPACT_MAP: a test fails when they differ, so a
# new crypto class cannot ship without a class decision.
QUANTUM_RISK_VULNERABLE: str = "Vulnerable"
QUANTUM_RISK_AT_RISK: str = "At Risk"

QUANTUM_RISK_CLASS_MAP: Dict[str, Optional[str]] = {
    "RSA": QUANTUM_RISK_VULNERABLE,
    "ECC": QUANTUM_RISK_VULNERABLE,
    "ECDSA": QUANTUM_RISK_VULNERABLE,
    "DH": QUANTUM_RISK_VULNERABLE,
    "DSA": QUANTUM_RISK_VULNERABLE,
    "WEAK_HASH": QUANTUM_RISK_AT_RISK,
    "MD5": QUANTUM_RISK_AT_RISK,
    "SHA1": QUANTUM_RISK_AT_RISK,
    "SHA-1": QUANTUM_RISK_AT_RISK,
    "WEAK_KEY_EXCHANGE": QUANTUM_RISK_AT_RISK,
    "DHE_EXPORT": QUANTUM_RISK_AT_RISK,
    "RC4": QUANTUM_RISK_AT_RISK,
    "3DES": QUANTUM_RISK_AT_RISK,
    "DES": QUANTUM_RISK_AT_RISK,
    # Operational expiry, not a quantum or weak-crypto fact: no class.
    "CODESIGN_EXPIRY": None,
    "CODESIGN_APPROACHING_EXPIRY": None,
}


def quantum_risk_for(crypto_class: Optional[str]) -> tuple[str, Optional[str]]:
    """``(quantum_risk sentence, quantum_risk_class)`` for one crypto class.

    One statement sets both (D-18). An unmatched class gets the fallback sentence and no class.
    """
    if crypto_class and crypto_class in ALGO_IMPACT_MAP:
        return ALGO_IMPACT_MAP[crypto_class][2], QUANTUM_RISK_CLASS_MAP.get(crypto_class)
    return FALLBACK_QUANTUM_RISK, None


# Phase 99 D-04/CTX-02: centralized remediation catalog — same key set as ALGO_IMPACT_MAP.
# Keys mirror ALGO_IMPACT_MAP — same key set, ordered identically.
# All copy verbatim from 99-UI-SPEC.md §Per-Finding Remediation Catalog (locked).
REMEDIATION_CATALOG: Dict[str, str] = {
    "RSA": (
        "Replace RSA keys with NIST PQC standard algorithms: ML-KEM (FIPS 203) for key"
        " encapsulation or ML-DSA (FIPS 204) for digital signatures. Prioritize certificates"
        " and TLS endpoints first."
    ),
    "ECC": (
        "Replace ECDSA/ECDH keys with ML-DSA (FIPS 204) for signatures or ML-KEM (FIPS 203)"
        " for key encapsulation. During transition, deploy hybrid TLS (X25519+ML-KEM) as an"
        " intermediate step."
    ),
    "ECDSA": (
        "Replace ECDSA/ECDH keys with ML-DSA (FIPS 204) for signatures or ML-KEM (FIPS 203)"
        " for key encapsulation. During transition, deploy hybrid TLS (X25519+ML-KEM) as an"
        " intermediate step."
    ),
    "DH": (
        "Disable finite-field Diffie–Hellman key exchange. Configure TLS to prefer X25519"
        " (classical) or X25519+ML-KEM hybrid groups; disable DHE cipher suites in the server's"
        " TLS configuration."
    ),
    "DSA": (
        "Disable DSA. Replace DSA-based SSH host keys and certificates with Ed25519 (short-term)"
        " or ML-DSA (FIPS 204) when library support is available."
    ),
    "WEAK_HASH": (
        "Replace MD5 in all signing, integrity, and authentication contexts. Use SHA-256 or"
        " SHA-3-256 as minimum. Reject MD5-signed certificates at the trust-store level."
    ),
    "MD5": (
        "Replace MD5 in all signing, integrity, and authentication contexts. Use SHA-256 or"
        " SHA-3-256 as minimum. Reject MD5-signed certificates at the trust-store level."
    ),
    "SHA1": (
        "Replace SHA-1 signatures with SHA-256 or stronger. Reissue any SHA-1-signed"
        " certificates. Configure TLS to reject SHA-1 in the signature_algorithms extension."
    ),
    "SHA-1": (
        "Replace SHA-1 signatures with SHA-256 or stronger. Reissue any SHA-1-signed"
        " certificates. Configure TLS to reject SHA-1 in the signature_algorithms extension."
    ),
    "WEAK_KEY_EXCHANGE": (
        "Remove all export-grade cipher suites from TLS configuration. Disable DHE_EXPORT and"
        " similar suites. Apply OS and application TLS hardening guides (e.g., Mozilla SSL"
        " Config Generator — Intermediate or Modern profile)."
    ),
    "DHE_EXPORT": (
        "Remove all export-grade cipher suites from TLS configuration. Disable DHE_EXPORT and"
        " similar suites. Apply OS and application TLS hardening guides (e.g., Mozilla SSL"
        " Config Generator — Intermediate or Modern profile)."
    ),
    "RC4": (
        "Disable RC4 in all TLS and non-TLS contexts. RC4 is prohibited by RFC 7465. Replace"
        " with AES-128-GCM or AES-256-GCM cipher suites."
    ),
    "3DES": (
        "Disable 3DES and DES cipher suites (Sweet32 / NIST SP 800-131A Rev 2 disallowed after"
        " 2023). Replace with AES-GCM. Verify no legacy application dependency remains before"
        " removal."
    ),
    "DES": (
        "Disable 3DES and DES cipher suites (Sweet32 / NIST SP 800-131A Rev 2 disallowed after"
        " 2023). Replace with AES-GCM. Verify no legacy application dependency remains before"
        " removal."
    ),
    # Phase 99 CTX-03: code-signing expiry remediation (D-07/D-08)
    "CODESIGN_EXPIRY": (
        "Renew the expired code-signing certificate immediately and re-sign all artifacts."
        " Revoke the expired certificate via the issuing CA and update any pinned certificate"
        " references in build pipelines."
    ),
    "CODESIGN_APPROACHING_EXPIRY": (
        "Renew this code-signing certificate before the not_after date. Update automated renewal"
        " policy and alert thresholds to trigger at 90 days remaining to prevent future expiry."
    ),
}

# D-02 / EXEC-02: minimum severity for a finding to generate a top-risk entry.
_RISK_SEVERITY_INCLUDE: frozenset[str] = frozenset({"CRITICAL", "HIGH", "MEDIUM"})

# D-02 / EXEC-02: keywords checked against finding title/category/check_id (case-insensitive).
# Ordered: first match wins for a given finding.
# Phase 255 D-23: each keyword is matched as a whole token (_ALGO_KEYWORD_PATTERNS below),
# which makes the old substring hazard ("CODESIGN_EXPIRY" containing "DES") moot; the
# order is kept anyway so precedence between keywords is unchanged.
_ALGO_KEYWORDS: tuple[str, ...] = (
    # Phase 99 CTX-03: code-signing expiry — matched via check_id field (A1 route).
    # Placed first to prevent false-match against "DES" substring.
    "CODESIGN_APPROACHING_EXPIRY",
    "CODESIGN_EXPIRY",
    "RSA",
    "ECC",
    "ECDSA",
    "DH",
    "DSA",
    "WEAK_HASH",
    "MD5",
    "SHA1",
    "SHA-1",
    "WEAK_KEY_EXCHANGE",
    "DHE_EXPORT",
    "RC4",
    "3DES",
    "DES",
)

# Phase 255 D-23 / A-11: whole-token patterns, one per _ALGO_KEYWORDS entry, same order.
# A keyword matches only when no letter or digit touches it, so "TLS-designated",
# "provides" and "includes" never read as DES and "EdDSA" never reads as DSA.
# Three explicit compound patterns keep a classification a reader needs:
#   DH    - also DHE, ECDH and ECDHE (forward-secrecy texts keep the DH narrative);
#   RSA   - also the DNSSEC names RSAMD5 / RSASHA1 / RSASHA256 / RSASHA512;
#   ECDSA - also the DNSSEC names ECDSAP256SHA256 / ECDSAP384SHA384.
# Patterns are fixed escaped literals with single lookarounds (linear; T-255-07).
_TOKEN_BEFORE = r"(?<![A-Z0-9])"
_TOKEN_AFTER = r"(?![A-Z0-9])"
_ALGO_KEYWORD_COMPOUNDS: Dict[str, str] = {
    "DH": _TOKEN_BEFORE + r"(?:EC)?DHE?" + _TOKEN_AFTER,
    "RSA": _TOKEN_BEFORE + r"RSA(?:" + _TOKEN_AFTER + r"|(?=MD5|SHA))",
    "ECDSA": _TOKEN_BEFORE + r"ECDSA(?:" + _TOKEN_AFTER + r"|(?=P(?:256|384)SHA))",
}
_ALGO_KEYWORD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (
        keyword,
        re.compile(
            _ALGO_KEYWORD_COMPOUNDS.get(
                keyword, _TOKEN_BEFORE + re.escape(keyword.upper()) + _TOKEN_AFTER
            )
        ),
    )
    for keyword in _ALGO_KEYWORDS
)

# ---------------------------------------------------------------------------
# D-05: Finding-type → effort/impact static map (EXEC-03)
# ---------------------------------------------------------------------------

# Keyed on roadmap item title keyword (case-insensitive substring match).
# Tuple: (effort_band, impact_band)
EFFORT_IMPACT_MAP: Dict[str, tuple[str, str]] = {
    # D-05 / EXEC-03: low-effort high-impact quick wins
    "certificate": ("LOW", "HIGH"),
    "tls 1.0": ("LOW", "HIGH"),
    "tls 1.1": ("LOW", "HIGH"),
    "ssl": ("LOW", "HIGH"),
    "rc4": ("LOW", "HIGH"),
    "3des": ("LOW", "HIGH"),
    "md5": ("LOW", "HIGH"),
    "sha-1": ("LOW", "HIGH"),
    "sha1": ("LOW", "HIGH"),
    # D-05 / EXEC-03: medium-effort high-impact
    "key exchange": ("MEDIUM", "HIGH"),
    "hybrid": ("MEDIUM", "HIGH"),
    "migration": ("MEDIUM", "HIGH"),
    "pqc": ("MEDIUM", "HIGH"),
    "post-quantum": ("MEDIUM", "HIGH"),
    "agility": ("MEDIUM", "HIGH"),
    # D-05 / EXEC-03: high-effort high-impact (infrastructure overhauls)
    "pki": ("HIGH", "HIGH"),
    "ca": ("HIGH", "HIGH"),
    "hsm": ("HIGH", "HIGH"),
    "kms": ("HIGH", "HIGH"),
    "rekey": ("HIGH", "MEDIUM"),
    # D-05 / EXEC-03: low-effort medium-impact (config/tuning)
    "config": ("LOW", "MEDIUM"),
    "cipher": ("LOW", "MEDIUM"),
    "ssh": ("LOW", "MEDIUM"),
    "protocol": ("MEDIUM", "MEDIUM"),
    # D-05 / EXEC-03: scanning / inventory (foundation, medium effort/impact)
    "inventory": ("MEDIUM", "MEDIUM"),
    "cbom": ("MEDIUM", "MEDIUM"),
    "audit": ("MEDIUM", "MEDIUM"),
}

# ---------------------------------------------------------------------------
# D-01: Narrative lead sentences — 5 scoring bands collapsed to 4 narrative tones
# UI-SPEC Copywriting Contract exact strings.
# ---------------------------------------------------------------------------

# EXCELLENT and GOOD both map to the GOOD narrative lead (per RESEARCH Pattern 4).
# MODERATE → FAIR lead; FAIR → POOR lead; POOR → CRITICAL lead.
_NARRATIVE_LEADS: Dict[str, str] = {
    # D-01 / EXEC-01 / RESEARCH Pattern 4: 5→4 collapse
    "EXCELLENT": (
        "This organization demonstrates strong quantum-readiness across its"
        " cryptographic infrastructure."
    ),
    "GOOD": (
        "This organization demonstrates strong quantum-readiness across its"
        " cryptographic infrastructure."
    ),
    "MODERATE": (
        "This organization has foundational cryptographic controls in place"
        " with meaningful gaps requiring attention."
    ),
    "FAIR": (
        "This organization's cryptographic posture presents significant"
        " exposure to quantum-era threats."
    ),
    "POOR": (
        "This organization's cryptographic posture is critically deficient"
        " and requires immediate remediation."
    ),
}

_NARRATIVE_LEAD_FALLBACK = (
    "No findings were detected. Verify scan coverage before distributing this report."
)

# Phase 188 SCORE-06 / plan 188-03 — composed ONCE, rendered verbatim on every
# headline-bearing report surface (CLI markdown, HTML, DOCX/PDF, writer.py compat
# markdown) when domains_assessed == 0. Never re-worded per surface — same
# honest-absence idiom as writer.py's closure-refusal statements. Never emit a
# fabricated "0 / 100" in its place. Lives HERE (not quirk.intelligence.scoring)
# because html_renderer.py/docx_renderer.py/technical.py are firewalled from
# ever importing that module (tests/test_cve_score_guard.py's ADVISORY-01 /
# T-156-04 / T-157-05 / T-160-04 / T-161-22 gates) — content_model.py is the
# seam every one of those renderers already imports from.
NOT_COMPUTED_STATEMENT = (
    "Readiness score not computed — no domain had assessable evidence."
)

# Phase 278 D-16 (SCORE-31): the fixed reason /api/scan/latest returns when
# evidence building or scoring raised. A different fact from the statement
# above (zero domains assessed): this one means the server failed. Fixed text
# so no exception text can reach a browser.
SCORE_FAILED_STATEMENT = (
    "Score not computed: scoring failed on the server; see the server log."
)


def dump_score_strings_json() -> str:
    """188 review WR-05 — generator for src/dashboard/src/lib/score-strings.json.

    The not-computed statement is composed ONCE and rendered verbatim on every
    surface; the executive dashboard page previously hardcoded a second copy
    as a JSX string literal, the exact drift pattern the severity-bands
    generated-artifact gate (quirk/severity_bands.py::dump_json) exists to
    kill. Same enforcement shape: the committed JSON must byte-match this
    function's output (tests/test_score_strings_freshness.py), and
    executive.tsx imports the JSON instead of hardcoding the sentence.
    """
    import json  # stdlib-only module contract (see quirk/severity_bands.py note)

    # Phase 258 D-12: the MEDIUM-ceiling reason template, defined once in the
    # stdlib-only quirk.score_strings (shared with the scorer, which composes
    # the live reason from it).
    from quirk.score_strings import MEDIUM_CEILING_REASON_TEMPLATE

    payload = {
        "not_computed_statement": NOT_COMPUTED_STATEMENT,
        "score_failed_statement": SCORE_FAILED_STATEMENT,
        "medium_ceiling_reason_template": MEDIUM_CEILING_REASON_TEMPLATE,
        "generated_by": "quirk.reports.content_model.dump_score_strings_json",
    }
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

# Phase 188 SCORE-06 / plan 188-03: the historical fixed 6-domain divisor,
# preserved ONLY as a render-time fallback for a pre-188 score_raw dict that
# has a computed score but no `score_divisor` key (a caller that predates
# SCORE-06 entirely, e.g. an external caller or an old test fixture). Task 1's
# own acceptance criterion locks `ExecContent.score_divisor` staying `None` for
# such a dict — this constant is deliberately NOT written back into the model;
# `effective_score_divisor()` below is the only place it is used, at render
# time, so every renderer keeps rendering the pre-188 rollup line it always
# rendered rather than silently dropping it.
_LEGACY_FULL_COVERAGE_DIVISOR: float = 1.5


def effective_score_divisor(
    score_total: Optional[int], score_divisor: Optional[float]
) -> Optional[float]:
    """Render-time-only divisor resolution — never stored back into ExecContent.

    Returns `score_divisor` unchanged when present. Returns `None` when
    `score_total` is `None` (not-computed — no meaningful divisor exists).
    Otherwise (a computed score with no `score_divisor`, i.e. a pre-188 caller)
    falls back to `_LEGACY_FULL_COVERAGE_DIVISOR` so existing rollup arithmetic
    keeps rendering unchanged for callers that never adopted SCORE-06.
    """
    if score_total is None:
        return None
    if score_divisor is not None:
        return score_divisor
    return _LEGACY_FULL_COVERAGE_DIVISOR


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def rollup_sum_of(
    score: Optional[Mapping[str, Any]], subscore_sum: Union[int, float]
) -> Union[int, float]:
    """Phase 257 SCORE-24 prep (RESEARCH F2, Q2): the rollup numerator to print.

    The scorer's own `rollup_sum` (its contribution sum) when the score dict
    carries a numeric one; otherwise `subscore_sum`, the caller's existing
    subscore arithmetic, so a score dict saved before Phase 257 renders exactly
    what it always rendered.
    """
    value = (score or {}).get("rollup_sum")
    return value if _is_number(value) else subscore_sum


def computed_score_of(score: Optional[Mapping[str, Any]]) -> Optional[int]:
    """Phase 257 SCORE-24 prep: the scorer's pre-ceiling `computed_score`, or None."""
    value = (score or {}).get("computed_score")
    return int(value) if _is_number(value) else None


def format_rollup_sum(value: Union[int, float]) -> str:
    """Phase 257 SCORE-24 prep: the one way every surface prints the rollup numerator.

    Integral values print as an int ("284", also for 284.0); a fractional
    contribution sum prints with one decimal ("284.2").
    """
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.1f}"
    return str(value)


def rollup_computed_score(
    raw_sum: Optional[Union[int, float]],
    divisor: Optional[float],
    computed_score: Optional[int] = None,
) -> Optional[int]:
    """The score the rollup arithmetic ACTUALLY produces, before any cap.

    **Phase 257 (SCORE-24 prep, RESEARCH F2):** the scorer now owns the pre-cap
    value. When `computed_score` is given (the score dict's structured
    `computed_score` key), it is returned as is, and the caller prints the
    scorer's `rollup_sum` as the numerator (rollup_sum_of()), so the equation
    stays true whatever aggregation compute_readiness_score() uses. The
    subscore arithmetic below is the fallback for score dicts saved before
    Phase 257, which carry neither key.

    Every surface renders the rollup as `raw_sum ÷ divisor = <score>`, and until
    2026-09-14 every surface substituted the **capped** score into it. On a
    capped estate that sentence is simply false: the multihost reference estate
    rendered `76 ÷ 1.25 = 15 / 100`, and 76 ÷ 1.25 is 61. 15 is what the
    consequence ceiling compressed 61 down to. A reader who checks the division
    — and in a scoring conversation someone does — finds an apparent arithmetic
    error on the page.

    The defect is older than scoring v3 but was mostly invisible under v2,
    because a computed score usually already sat inside its cap band and the
    equation held by coincidence. v3 caps hard and often, so it now shows on
    most real estates.

    The fallback reproduces the scorer's pre-257 derivation, the plain mean of
    the assessed domains (`raw_sum / divisor`, `divisor = domains_assessed * 25
    / 100`). Since Phase 257 SCORE-24 the scorer no longer takes that mean: it
    anchors on the base domains (`_aggregate_headline` in
    quirk.intelligence.scoring), so for a current score dict `computed_score`
    is the only true value and the fallback applies only to a dict saved before
    Phase 257, which was scored by the plain mean. Before Phase 257 the pre-cap
    value survived only inside the `rating_cap_reason` prose as "(computed N)",
    and parsing prose back into a number would be worse than reproducing one
    documented line of arithmetic.

    **If `compute_readiness_score()` ever changes how the pre-cap total is
    derived, this must change with it.** That coupling is not left to memory:
    `tests/test_rollup_arithmetic_is_true.py` asserts this helper agrees with
    the model's own "(computed N)" for a capped estate, so a divergence fails a
    test rather than silently misprinting a client report.

    Returns None when either input is missing (not-computed score), matching
    `effective_score_divisor()`'s contract so callers can guard once.
    """
    if not divisor:
        return None
    if computed_score is not None:
        return int(computed_score)
    if raw_sum is None:
        return None
    return int(round(raw_sum / divisor))


# Phase 188 SCORE-06 / plan 188-03: legacy full-coverage domain count, paired
# with _LEGACY_FULL_COVERAGE_DIVISOR above (1.5 == 6 * 25 / 100).
_LEGACY_FULL_COVERAGE_DOMAINS: int = 6


def effective_domain_counts(
    score_total: Optional[int], domains_assessed: int, domains_total: int
) -> tuple[int, int]:
    """Render-time-only domain-count resolution — never stored back into ExecContent.

    Mirrors `effective_score_divisor()`'s fallback: a computed score with
    `domains_total == 0` (a pre-188 score_raw dict, which defaults both count
    fields to 0) is assumed to have assessed all six legacy pillars, so the
    coverage prose keeps reading correctly for callers that never adopted
    SCORE-06. A not-computed score or a real SCORE-06 count (domains_total > 0)
    passes through unchanged.
    """
    if score_total is None or domains_total:
        return domains_assessed, domains_total
    return _LEGACY_FULL_COVERAGE_DOMAINS, _LEGACY_FULL_COVERAGE_DOMAINS

# ---------------------------------------------------------------------------
# D-06: Congruence guard (TRANS-03)
# ---------------------------------------------------------------------------

# Threshold: number of CRITICAL findings allowed per headline band.
# None = no restriction (FAIR/POOR can coexist with any severity mix).
#
# Phase 184.4 D-04: the VALUES now live in quirk/severity_bands.py — the
# single stdlib-only shared module also read by quirk/intelligence/scoring.py
# and quirk/reports/html_renderer.py. The module-local name
# `_BAND_CRITICAL_THRESHOLD` is kept as an alias (not renamed) because
# `_check_congruence()` below and existing tests reference it by that name;
# the guard's semantics are UNCHANGED, only the source of the numbers moved.
from quirk.severity_bands import BAND_CRITICAL_ALLOWANCE as _BAND_CRITICAL_THRESHOLD


class ReportCongruenceError(ValueError):
    """D-06 / TRANS-03: raised when exec headline band contradicts severity counts.

    Message matches UI-SPEC Copywriting Contract exactly:
      "Report generation halted: executive headline '{band}' is inconsistent
       with {n} CRITICAL finding(s). Review findings before generating the report."
    """


def _check_congruence(band: str, sev_counts: Dict[str, int]) -> None:
    """D-06 / TRANS-03: fail-fast if headline band contradicts finding severity counts.

    Called by build_exec_content() before returning — raises before any I/O.

    Args:
        band: The headline rating band from score_raw["rating"] ("EXCELLENT" …"POOR").
        sev_counts: Severity count dict from findings {"CRITICAL": n, "HIGH": n, …}.

    Raises:
        ReportCongruenceError: if band is EXCELLENT/GOOD/MODERATE and CRITICAL > 0.
    """
    threshold = _BAND_CRITICAL_THRESHOLD.get(band)
    if threshold is None:
        return  # D-06: FAIR / POOR — no restriction
    n_critical = sev_counts.get("CRITICAL", 0)
    if n_critical > threshold:
        raise ReportCongruenceError(
            f"Report generation halted: executive headline '{band}' is inconsistent"
            f" with {n_critical} CRITICAL finding(s)."
            f" Review findings before generating the report."
        )


def assert_congruent(band: str, findings: List[Dict[str, Any]]) -> None:
    """Public D-06 guard for callers that render WITHOUT a prebuilt ExecContent.

    WR-05: the backward-compat (`exec_content is None`) paths in both renderers
    must remain fail-closed — an EXCELLENT/GOOD/MODERATE band rendered alongside a
    CRITICAL finding is the exact incongruence ReportCongruenceError exists to block.
    Wraps the severity tally + guard so the rule lives in one place.

    Raises:
        ReportCongruenceError: if band contradicts the findings' CRITICAL count.
    """
    _check_congruence(band, _count_severities(findings))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _classify_finding(finding: Dict[str, Any]) -> Optional[str]:
    """D-02: map a finding to a crypto-class key in ALGO_IMPACT_MAP.

    Inspects finding severity (must be in _RISK_SEVERITY_INCLUDE) and then
    title/description/category/check_id for whole-token keyword matches
    (case-insensitive; Phase 255 D-23). Returns None if no match or severity below threshold.
    """
    severity = str(finding.get("severity", "")).upper()
    if severity not in _RISK_SEVERITY_INCLUDE:
        return None

    # Build search string from all available finding text fields
    search_text = " ".join([
        str(finding.get("title", "")),
        str(finding.get("description", "")),
        str(finding.get("category", "")),
        str(finding.get("check_id", "")),
    ]).upper()

    for keyword, pattern in _ALGO_KEYWORD_PATTERNS:
        if pattern.search(search_text):
            return keyword
    return None


def _build_top_risks(findings: List[Dict[str, Any]]) -> List[RiskItem]:
    """D-02 / EXEC-02: select top-risks from ALGO_IMPACT_MAP based on findings.

    Returns unique RiskItems ordered by severity (CRITICAL > HIGH > MEDIUM).
    Executive-tier framing only — no per-finding "so what" prose (Phase 99).
    """
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    seen_labels: set[str] = set()
    candidates: List[tuple[int, RiskItem]] = []

    for finding in findings:
        crypto_class = _classify_finding(finding)
        if crypto_class is None:
            continue
        risk_label, impact_sentence, _ = ALGO_IMPACT_MAP[crypto_class]
        if risk_label in seen_labels:
            continue
        seen_labels.add(risk_label)
        severity = str(finding.get("severity", "MEDIUM")).upper()
        sort_key = severity_order.get(severity, 99)
        candidates.append((sort_key, RiskItem(
            risk_label=risk_label,
            impact_sentence=impact_sentence,
            severity=severity,
        )))

    candidates.sort(key=lambda t: t[0])
    return [item for _, item in candidates]


def _enrich_roadmap_item(raw: Dict[str, Any]) -> RoadmapItem:
    """D-05 / EXEC-03: attach effort/impact bands to a raw roadmap item dict.

    Looks up the item title in EFFORT_IMPACT_MAP (case-insensitive substring).
    Falls back to ("MEDIUM", "MEDIUM") when no keyword matches.
    """
    title = str(raw.get("title", ""))
    title_lower = title.lower()

    effort = "MEDIUM"
    impact = "MEDIUM"
    for keyword, (e, i) in EFFORT_IMPACT_MAP.items():
        if keyword in title_lower:
            effort, impact = e, i
            break

    priority_score = float(IMPACT_RANK[impact]) * (4 - EFFORT_RANK[effort])

    return RoadmapItem(
        phase=str(raw.get("phase", "")),
        title=title,
        why=str(raw.get("why", "")),
        owner_placeholder=str(raw.get("owner_placeholder", "")),
        timeframe=str(raw.get("timeframe", "")),
        effort=effort,
        impact=impact,
        priority_score=priority_score,
        # Phase 201 Plan 05 (LIFT-01): carry-through only — the raw dict's
        # score_lift key was attached by the writer/executive caller, not
        # computed here. `.get()` yields None for a raw dict lacking the key
        # (unmodelable item or a caller that never attached lifts).
        score_lift=raw.get("score_lift"),
    )


def _sort_roadmap_items(items: List[RoadmapItem]) -> List[RoadmapItem]:
    """D-04 / EXEC-03: sort within each NOW/NEXT/LATER bucket.

    High-impact/low-effort first (highest priority_score first).
    Tie-broken by original list order (stable sort preserves _priority ordering).
    """
    bucket_order = {"NOW": 0, "NEXT": 1, "LATER": 2}
    # Stable sort: primary key = bucket, secondary = -priority_score (descending)
    return sorted(
        items,
        key=lambda r: (bucket_order.get(r.phase, 99), -r.priority_score),
    )


def _count_severities(findings: List[Dict[str, Any]]) -> Dict[str, int]:
    """TRANS-03 / D-06: count findings by severity in a single pass.

    Computed once in build_exec_content(); injected into ExecContent.sev_counts
    so both renderers and the congruence guard share the same counts.
    """
    counts: Dict[str, int] = {}
    for finding in findings:
        sev = str(finding.get("severity", "UNKNOWN")).upper()
        counts[sev] = counts.get(sev, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Public builder
# ---------------------------------------------------------------------------

def build_exec_content(
    score_raw: Dict[str, Any],
    findings: List[Dict[str, Any]],
    roadmap_items: List[Dict[str, Any]],
    *,
    projected_score: Optional[float] = None,
) -> ExecContent:
    """D-03: build the shared ExecContent from canonical scoring-engine output.

    Must be called with score_raw from compute_readiness_score() directly
    (canonical keys: "score", "rating", "subscores", "drivers") — NOT the
    writer.py compat wrapper (which uses "total"). See RESEARCH Pitfall 1.

    D-06 / TRANS-03: calls _check_congruence() before returning. Any
    ReportCongruenceError propagates to the caller (write_reports in writer.py)
    before any file I/O is performed.

    Args:
        score_raw: Output of compute_readiness_score() with keys:
                   "score" (int), "rating" (str), "subscores" (dict),
                   "drivers" (list[str]).
        findings: List of finding dicts (title, description, severity, …).
        roadmap_items: List of raw roadmap item dicts from build_phased_roadmap().
        projected_score: Phase 201 Plan 05 (LIFT-03) — optional aggregate
            forward-projection from
            quirk.intelligence.score_lift.compute_projected_score(). `None`
            when no projection is available; never affects score_total.

    Returns:
        ExecContent instance ready for both renderers.

    Raises:
        ReportCongruenceError: if the headline band contradicts severity counts (D-06).
    """
    # TRANS-01/D-07: extract from canonical score_raw keys (NOT "total" — Pitfall 1)
    # Phase 188 SCORE-06 / plan 188-03: score_raw["score"] is None when zero domains
    # were assessed. Plan 188-01 minimally coerced this to `int(... or 0)` as
    # crash-prevention; that fabricated a "0" score which CONTEXT.md's honest-absence
    # clause forbids. score_total now stays None so every renderer can distinguish
    # "scored zero" from "not computed" — see the not-computed bypass below.
    _raw_score = score_raw.get("score")
    score_total: Optional[int] = int(_raw_score) if _raw_score is not None else None
    score_band: str = str(score_raw.get("rating", "POOR"))
    subscores: Dict[str, Any] = dict(score_raw.get("subscores") or {})

    # Phase 188 SCORE-06 / plan 188-03: coverage-disclosure seam — pass-through only,
    # computed once in scoring.py (plan 188-01), never re-derived here.
    domains_assessed: int = int(score_raw.get("domains_assessed") or 0)
    domains_total: int = int(score_raw.get("domains_total") or 0)
    score_divisor: Optional[float] = score_raw.get("score_divisor")
    coverage_disclosure: str = str(score_raw.get("coverage_disclosure") or "")
    scoring_version: Optional[str] = score_raw.get("scoring_version")

    # TRANS-01: raw_sum from subscores; 0 when subscores is empty — no error (Pitfall 3).
    # Defensive against malformed/non-numeric subscore values (calibration-injected
    # strings, None, "—"): sum only numeric entries so build never raises mid-report
    # after earlier artifacts were already written (CR-01). bool is an int subclass
    # and is intentionally excluded as non-meaningful.
    raw_sum: Union[int, float] = int(
        sum(
            v
            for v in subscores.values()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        )
    )
    # Phase 257 SCORE-24 prep (F2, Q2): the scorer's structured rollup keys win
    # when present; the subscore sum above is the fallback for older dicts.
    computed_score: Optional[int] = computed_score_of(score_raw)
    rollup_sum: Optional[float] = (
        score_raw.get("rollup_sum") if _is_number(score_raw.get("rollup_sum")) else None
    )
    raw_sum = rollup_sum_of(score_raw, raw_sum)

    # Phase 188 SCORE-06 / plan 188-03: a not-computed score has no band that could
    # possibly exist in _NARRATIVE_LEADS ("NOT_ASSESSED" is not a key there), so the
    # ordinary .get() already falls back correctly — this comment documents that the
    # fallback path below is the not-computed narrative, not an oversight.
    # D-01 / EXEC-01: narrative lead from band (5→4 collapse per RESEARCH Pattern 4)
    narrative_lead = _NARRATIVE_LEADS.get(score_band, _NARRATIVE_LEAD_FALLBACK)

    # D-01 / EXEC-01: narrative drivers from score_raw["drivers"]. The canonical
    # scoring schema emits driver dicts ({"reason"/"label": ..., ...}); normalize to
    # the reason clause here so renderers receive plain strings (matches writer.py
    # compat path `[d["reason"] for d in ...]`). Defensive against str/dict shapes;
    # a dict lacking both reason and label is dropped rather than rendered as a raw
    # Python dict repr in the narrative (WR-02).
    narrative_drivers: List[str] = []
    for _d in (score_raw.get("drivers") or []):
        if isinstance(_d, dict):
            _text = _d.get("reason") or _d.get("label")
        else:
            _text = _d
        if _text:
            narrative_drivers.append(str(_text))

    # TRANS-03 / D-06: severity counts computed ONCE — single source for guard + renderers
    sev_counts = _count_severities(findings)

    # D-06: congruence guard — raises before any I/O if band contradicts severity.
    # Phase 188 SCORE-06 / plan 188-03: a not-computed score (score_total is None,
    # score_band "NOT_ASSESSED") has no real band to contradict severity counts —
    # skip the guard entirely rather than weakening it for any actual band. This is
    # the ONLY bypass condition; every real band (EXCELLENT..POOR) still goes
    # through the unmodified guard below.
    if score_total is not None and score_band != "NOT_ASSESSED":
        _check_congruence(score_band, sev_counts)

    # D-02 / EXEC-02: top-risks from static ALGO_IMPACT_MAP
    top_risks = _build_top_risks(findings)

    # D-05 / EXEC-03: enrich roadmap items with effort/impact, then D-04 sort
    enriched = [_enrich_roadmap_item(r) for r in roadmap_items]
    sorted_roadmap = _sort_roadmap_items(enriched)

    return ExecContent(
        narrative_lead=narrative_lead,
        narrative_drivers=narrative_drivers,
        top_risks=top_risks,
        roadmap_items=sorted_roadmap,
        score_total=score_total,
        score_band=score_band,
        subscores=subscores,
        raw_sum=raw_sum,
        sev_counts=sev_counts,
        # WR-01: the ONE read of score_raw["rating_cap_reason"] in the
        # codebase. Every renderer now reads exec_content.rating_cap_reason.
        # `.get()` so a pre-184.4-shaped score dict yields None rather than
        # raising — absence and None both mean "not capped".
        rating_cap_reason=score_raw.get("rating_cap_reason"),
        # Phase 188 SCORE-06 / plan 188-03: coverage-disclosure seam pass-through.
        domains_assessed=domains_assessed,
        domains_total=domains_total,
        score_divisor=score_divisor,
        coverage_disclosure=coverage_disclosure,
        scoring_version=scoring_version,
        computed_score=computed_score,
        rollup_sum=rollup_sum,
        # Phase 201 Plan 05 (LIFT-03): pass-through only — computed by the
        # caller (writer.py/executive.py) via compute_projected_score(),
        # never re-derived here.
        projected_score=projected_score,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

__all__ = [
    # Dataclasses
    "RiskItem",
    "RoadmapItem",
    "ExecContent",
    # Static maps
    "ALGO_IMPACT_MAP",
    "EFFORT_IMPACT_MAP",
    "EFFORT_RANK",
    "IMPACT_RANK",
    # Phase 99 CTX-01/CTX-02: per-finding context catalog + fallback
    "REMEDIATION_CATALOG",
    "FALLBACK_QUANTUM_RISK",
    # Phase 279 D-08/D-18: the class that goes with each sentence
    "QUANTUM_RISK_CLASS_MAP",
    "QUANTUM_RISK_VULNERABLE",
    "QUANTUM_RISK_AT_RISK",
    "quantum_risk_for",
    "NOT_COMPUTED_STATEMENT",
    "SCORE_FAILED_STATEMENT",
    "LIVENESS_PRIVILEGE_FALLBACK_LINE",
    "effective_score_divisor",
    "effective_domain_counts",
    "rollup_computed_score",
    "rollup_sum_of",
    "computed_score_of",
    "format_rollup_sum",
    # Error
    "ReportCongruenceError",
    # Functions
    "_check_congruence",
    "_classify_finding",
    "build_exec_content",
    "assert_congruent",
]
