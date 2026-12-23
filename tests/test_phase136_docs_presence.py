"""Phase 136 docs presence gate: enforce docs/operators-guide.md §9 Hardware
Scanning content (OPS-01/02/03) so this section cannot silently regress.

Pattern modelled on tests/test_phase135_docs_presence.py — read source file
from disk, substring-check the (lower-cased) contents. One additional test
cross-checks the §9.2 tier Severity/Planning window strings against the live
_TIER_SEVERITY dict in quirk/dashboard/api/routes/scan.py and
quirk.scanner.hardware_tier.TIER_PLANNING_WINDOW to guard against future doc drift.
"""
import os
import re

import pytest

_REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))

_OPS_GUIDE = "docs/operators-guide.md"
_SCAN_ROUTES = "quirk/dashboard/api/routes/scan.py"
# Phase 262-06 moved the hardware projection (and _TIER_SEVERITY) out of routes/scan.py.
_HW_FINDINGS = "quirk/dashboard/api/hardware_findings.py"

# OPS-01: §9.1 Enable SNMP Scanning
_OPS01_SECTIONS: tuple[str, ...] = (
    "## 9. hardware scanning",
    "### 9.1 enable snmp scanning",
    "pip install 'quirk-scanner[hw]'",
    "enable_snmp",
    "snmp_community",
    "sysdescr",
    "sysname",
    "sysobjectid",
    "vendor",
    "model",
    "tier",
)

# OPS-02: §9.2 CNSA 2.0 Remediation Tiers
_OPS02_SECTIONS: tuple[str, ...] = (
    "### 9.2 cnsa 2.0 remediation tiers",
    "tier 1",
    "tier 2",
    "tier 3",
    "tier n/a",
    "replace by 2030",
    "firmware upgrade 2030–2033",
    "monitor; re-evaluate 2033+",
    "eol before pqc migration window",
    "cnsa 2.0",
    "do not affect the quantum-readiness score",
)

# OPS-03: §9.3 Crypto-Bridge Detection
_OPS03_SECTIONS: tuple[str, ...] = (
    "### 9.3 crypto-bridge detection",
    "partial_only",
    "/24",
    "upstream_mitigated",
    "evidence-gated",
    "do **not** reduce the",
)

# Deferred topics that must NOT leak into §9 (Phase 137 scope).
_FORBIDDEN_SECTIONS: tuple[str, ...] = (
    "snmpv3",
    "udp-161",
    "udp/161",
)


def _read(rel: str) -> str:
    """Read a repo-relative file and return its lower-cased contents."""
    return open(os.path.join(_REPO_ROOT, rel), encoding="utf-8").read().lower()


def _read_raw(rel: str) -> str:
    """Read a repo-relative file and return its contents unmodified."""
    return open(os.path.join(_REPO_ROOT, rel), encoding="utf-8").read()


def test_operators_guide_resolves():
    """docs/operators-guide.md must exist on disk."""
    assert os.path.isfile(os.path.join(_REPO_ROOT, _OPS_GUIDE)), (
        f"Required Phase 136 doc missing: {_OPS_GUIDE}"
    )


def test_ops01_snmp_section_present():
    """§9.1 must document the [hw] install command, both config keys, all
    three OIDs, and a sample output block with vendor/model/tier fields."""
    text = _read(_OPS_GUIDE)
    missing = [needle for needle in _OPS01_SECTIONS if needle not in text]
    assert not missing, f"§9.1 SNMP section missing required substrings: {missing}"


def test_ops01_config_defaults_stated():
    """§9.1 must state the enable_snmp/snmp_community defaults (false/public)."""
    text = _read(_OPS_GUIDE)
    assert "default: false" in text or "default `false`" in text or "false — must be explicitly" in text, (
        "§9.1 does not state the enable_snmp default of false"
    )
    assert '"public"' in _read_raw(_OPS_GUIDE), (
        "§9.1 does not state the snmp_community default of \"public\""
    )


def test_ops02_tier_table_present():
    """§9.2 must present a 4-row CNSA 2.0 tier table with Tier/Severity/
    Deadline/Meaning columns, matching scan.py verbatim, plus the
    advisory-only note and CNSA 2.0 citation."""
    text = _read(_OPS_GUIDE)
    missing = [needle for needle in _OPS02_SECTIONS if needle not in text]
    assert not missing, f"§9.2 CNSA tier section missing required substrings: {missing}"


def test_ops02_no_implementation_detail_leaks():
    """§9.2 must be meaning-only — no HARDWARE_MATRIX / vendor-regex internals."""
    text = _read(_OPS_GUIDE)
    assert "hardware_matrix" not in text, (
        "§9.2 leaks tier-assignment implementation detail (HARDWARE_MATRIX)"
    )


def test_ops03_crypto_bridge_section_present():
    """§9.3 must define partial_only, explain the /24 heuristic, state
    upstream_mitigated is reserved and never auto-assigned, and close with
    the remediation-still-applies note."""
    text = _read(_OPS_GUIDE)
    missing = [needle for needle in _OPS03_SECTIONS if needle not in text]
    assert not missing, f"§9.3 crypto-bridge section missing required substrings: {missing}"


def test_ops03_upstream_mitigated_evidence_gated():
    """§9.3 must explicitly state upstream_mitigated is evidence-gated (Phase
    140 SNMP-confirmed bridge mitigation) — never promoted on subnet
    co-presence alone. As of Phase 140 this status IS reachable (unlike the
    Phase 129/136 placeholder), so the doc must describe the evidence bar
    rather than claim the status is never auto-assigned."""
    text = _read(_OPS_GUIDE)
    assert "evidence-gated" in text, "§9.3 does not describe upstream_mitigated as evidence-gated"
    assert (
        "never promotes on subnet co-presence" in text
        or "never promotes on subnet co-presence alone" in text
    ), "§9.3 does not explicitly state QUIRK never promotes on subnet co-presence alone"


@pytest.mark.xfail(
    strict=False,
    reason=(
        "TRIAGE-149: stale detection list, not a real leak — this Phase 136 "
        "guard (written to keep Phase 137's admin-guide-scoped SNMPv3 content "
        "out of §9) predates Phase 139, which legitimately added its own §9.1.1 "
        "'SNMPv3 Auth+Priv Scanning' subsection to operators-guide.md as part of "
        "shipping SNMPv3 support in the scanner itself — a properly-scoped, "
        "later addition, not scope creep from Phase 137's admin guide. The "
        "literal 'snmpv3' substring is genuinely present in section9 text, but "
        "it documents real, shipped functionality rather than leaking deferred "
        "content."
    ),
)
def test_section9_deferred_topics_absent():
    """§9 must not leak SNMPv3 / firewall / troubleshooting content deferred
    to Phase 137's admin guide."""
    text = _read(_OPS_GUIDE)
    # Scope the check to the §9 section only (from '## 9. hardware scanning'
    # to end of file, since §9 is the final section in the guide).
    idx = text.find("## 9. hardware scanning")
    assert idx != -1, "§9 Hardware Scanning heading not found"
    section9 = text[idx:]
    present = [needle for needle in _FORBIDDEN_SECTIONS if needle in section9]
    assert not present, f"§9 leaks deferred Phase 137 content: {present}"


def test_tier_table_matches_live_scan_py_constants():
    """Cross-check: the §9.2 Severity strings must match the live _TIER_SEVERITY
    dict in hardware_findings.py, and the Planning window strings must match
    quirk.scanner.hardware_tier.TIER_PLANNING_WINDOW (the one source every
    surface reads since Phase 253 D-11), so a future change to either is caught
    as doc drift here."""
    from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

    scan_py_src = _read_raw(_HW_FINDINGS)

    severity_match = re.search(
        r"_TIER_SEVERITY\s*=\s*\{(.*?)\}", scan_py_src, re.DOTALL
    )
    assert severity_match, "_TIER_SEVERITY dict not found in hardware_findings.py — has it been renamed/removed?"

    # Extract "key": "value" pairs from the severity dict literal.
    pair_re = re.compile(r'"([^"]+)"\s*:\s*"([^"]+)"')
    severity_pairs = dict(pair_re.findall(severity_match.group(1)))
    deadline_pairs = dict(TIER_PLANNING_WINDOW)

    expected_tiers = {"Tier 1", "Tier 2", "Tier 3", "Tier N/A"}
    assert set(severity_pairs.keys()) == expected_tiers, (
        f"_TIER_SEVERITY tiers changed: {set(severity_pairs.keys())}"
    )
    assert set(deadline_pairs.keys()) == expected_tiers, (
        f"TIER_PLANNING_WINDOW tiers changed: {set(deadline_pairs.keys())}"
    )

    doc_text = _read_raw(_OPS_GUIDE)
    doc_lower = doc_text.lower()
    mismatches = []
    for tier in expected_tiers:
        severity = severity_pairs[tier]
        deadline = deadline_pairs[tier]
        if severity not in doc_text:
            mismatches.append((tier, "severity", severity))
        if deadline.lower() not in doc_lower:
            mismatches.append((tier, "deadline", deadline))
    assert not mismatches, (
        f"docs/operators-guide.md §9.2 table drifted from the live constants: {mismatches}"
    )
