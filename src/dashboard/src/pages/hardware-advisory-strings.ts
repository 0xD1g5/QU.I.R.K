// Phase 259 D-08 / D-10 / HWCVE-04 — strings for the /print Hardware PQC
// Advisory (the dashboard Export PDF). The CLI report's
// quirk/reports/html_renderer.py render_hardware_section is canonical
// (256 D-01); each constant below is a per-surface copy of its Python
// original and is pinned to it by tests/test_print_hardware_advisory_parity.py.
// Edit the Python original first, then this copy. Keep each string on one line
// in double quotes: the parity test reads them from this source.

// html_renderer.render_hardware_section <summary> heading text.
export const HARDWARE_ADVISORY_HEADING = "Hardware PQC Advisory"

// html_renderer.render_hardware_section <summary> sub-label.
export const NOT_IN_SCORE_TEXT = "not included in readiness score"

// html_renderer._HARDWARE_ADVISORY_CAPTION (the closing disclaimer is verbatim;
// the CNSA attribution gate under tests/ exempts exactly this negation).
export const HARDWARE_ADVISORY_CAPTION = "Advisory only — hardware findings are not scored and do not affect the readiness score. Listed for post-quantum migration planning only. Planning windows are QU.I.R.K. targets, not NSA CNSA 2.0 deadlines."

// html_renderer._BRIDGE_CAVEAT — appended to the caption paragraph after one
// space when any device is upstream_mitigated.
export const BRIDGE_CAVEAT = "Based on SNMP-derived network-path evidence; not independently confirmed by traffic inspection."

// html_renderer._OTICS_ABORT_CAVEAT — shown when any Modbus/BACnet probe state
// is in ABORTED_PROBE_STATES.
export const OTICS_ABORT_CAVEAT = "Modbus/BACnet probe aborted — error or anomalous response. The device returned an error response or a malformed frame, reset the connection, or timed out; QU.I.R.K. stopped probing this host after one request per its one-strike safety policy. Worth a closer manual look."

// html_renderer._CVE_SECTION_NOTE — shown when any device has cve_attempted.
export const CVE_SECTION_NOTE = "CVE correlation is advisory — not a severity finding or score input. Verify each CVE against the linked NVD entry before acting on it."

// html_renderer._CVE_STALENESS_CAVEAT — a str.format template; fill it with
// formatCveStalenessCaveat().
export const CVE_STALENESS_CAVEAT = "CVE snapshot last verified {last_verified} — may be outdated (re-verified every {threshold} days)."

// quirk/scanner/hw_cve.py STALENESS_THRESHOLD_DAYS (the CLI formats the
// caveat with it, so a cadence change must reach the PDF too).
export const CVE_STALENESS_THRESHOLD_DAYS = 30

// html_renderer.PARTIAL_SCAN_BANNER — rendered outside the advisory body.
export const PARTIAL_SCAN_BANNER = "Partial re-probe — check-in scan; not a full assessment."

// html_renderer.render_hardware_section <th> texts, in CLI column order.
export const HARDWARE_ADVISORY_COLUMNS = [
  "Tier",
  "Vendor",
  "Model",
  "Host:Port",
  "PQC Status",
  "Confidence",
  "EOL Date",
  "Planning Window",
  "SNMP",
  "Modbus",
  "BACnet",
  "Bridge Status",
  "CVEs",
] as const

// html_renderer.render_hardware_section TIER_ORDER (unknown tiers sort last, 99).
export const TIER_ORDER: Record<string, number> = {
  "Tier 1": 0,
  "Tier 2": 1,
  "Tier 3": 2,
  "Tier N/A": 3,
}

// html_renderer._ABORTED_PROBE_STATES — the OT abort caveat condition.
export const ABORTED_PROBE_STATES: readonly string[] = [
  "aborted_anomalous_response",
  "aborted_error_response",
]

export function formatCveStalenessCaveat(
  lastVerified: string,
  threshold: number = CVE_STALENESS_THRESHOLD_DAYS,
): string {
  return CVE_STALENESS_CAVEAT.replace("{last_verified}", lastVerified).replace(
    "{threshold}",
    String(threshold),
  )
}

// 259 review IN-04: an own-property check, so a prototype key ("toString")
// never returns a function (NaN in the sort); mirrors Python's .get(tier, 99).
export function tierRank(tier: string | null | undefined): number {
  return tier != null && Object.hasOwn(TIER_ORDER, tier) ? TIER_ORDER[tier] : 99
}
