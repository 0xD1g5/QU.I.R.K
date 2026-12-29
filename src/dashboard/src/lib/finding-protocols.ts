// Phase 279 plan 04 (DASH-18, D-05, D-06, D-07): types, lookup and matching for the Findings protocol
// filter. The options themselves live in finding-protocols.json, which tests/test_finding_protocol_options_279.py
// checks against every protocol the code can store or emit. This file holds no protocol name.
import definition from "./finding-protocols.json"

export interface ProtocolOption {
  value: string
  label: string
  /** Stored protocol values the option shows. Matching is exact and case-sensitive. */
  protocols: readonly string[]
  /** Only "Other" has it: it shows what no option lists. */
  catch_all?: boolean
}

export interface ProtocolGroup {
  heading: string
  options: readonly ProtocolOption[]
}

/** "All Protocols": first in the menu and outside every group. */
export const ALL_OPTION: { value: string; label: string } = definition.all

export const PROTOCOL_GROUPS: readonly ProtocolGroup[] = definition.groups as ProtocolGroup[]

/** Label shown for each source code the API sends (S3 of the UI-SPEC). */
export const SOURCE_LABELS: Readonly<Record<string, string>> = definition.sources

const OPTIONS: readonly ProtocolOption[] = PROTOCOL_GROUPS.flatMap((g) => g.options)

const LISTED = new Set<string>(OPTIONS.flatMap((o) => o.protocols))

/** The eight broker labels, from the BROKER option (the Python evaluator's set is pinned to it by pytest). */
export const BROKER_PROTOCOLS: readonly string[] = OPTIONS.find((o) => o.value === "BROKER")?.protocols ?? []

/**
 * ALL matches everything. "Other" (the catch-all) matches a finding with no protocol, an empty or
 * blank one, or one no option lists, so no finding is only reachable under All. Any other option
 * matches exactly the protocols it lists.
 */
export function matchesProtocolFilter(protocol: string | null | undefined, filter: string): boolean {
  if (filter === definition.all.value) return true
  const option = OPTIONS.find((o) => o.value === filter)
  if (!option) return protocol === filter
  if (option.catch_all) {
    if (typeof protocol !== "string" || protocol.trim() === "") return true
    return !LISTED.has(protocol)
  }
  return typeof protocol === "string" && option.protocols.includes(protocol)
}
