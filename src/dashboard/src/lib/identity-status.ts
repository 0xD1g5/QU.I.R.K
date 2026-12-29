// Phase 279 DASH-17 (D-01, D-02, D-03, D-17, D-25, D-31): what an Identity card says.
//
// One pure function. The rules below are written in the order of the two precedence tables of
// 279-UI-SPEC.md section S1 ("Precedence: the first row that matches gives the label" and "Note:
// the first row that matches") so a reader can compare them line by line. The page reads no title
// and no description: its facts are the findings' severities, the server's `identity_checks`
// count for the protocol and the protocol's phase record.
//
// The old all-clear label is gone (D-01): a card that holds findings is never clean, and a card
// without findings says Ran, Skipped, Failed, Incomplete or Not Scanned.

import { humanSkipReason, isPhaseError, otherTargetsNoResult } from "@/lib/coverage-reason"

export type IdentityCardLabel =
  | "Critical"
  | "At Risk"
  | "Needs Review"
  | "Low Risk"
  | "Failed"
  | "Incomplete"
  | "Info only"
  | "Ran"
  | "Skipped"
  | "Not Scanned"

export interface IdentityPhaseRecord {
  status: string
  reason: string | null
  detail: string | null
}

export interface IdentityCardStatus {
  /** Count of findings only; checks that were not completed are never added to it. */
  count: number
  label: IdentityCardLabel
  /** The line under the count, or null for no note element. */
  note: string | null
}

/** Reasons of a phase that did not run for a configuration, input or environment cause. */
const NOT_RUN_REASONS: readonly string[] = [
  "missing-extra",
  "missing-binary",
  "no-eligible-targets",
  "missing-credentials",
  "internal-target-refused",
  "invalid-config",
]

type PhaseGroup = "ran" | "crashed" | "tried" | "empty" | "not-run" | "off"

/** The groups of the "Phase reasons, when the phase did not run" table. */
function phaseGroup(phase: IdentityPhaseRecord | null | undefined): PhaseGroup {
  if (!phase) return "off"
  if (phase.status === "ran") return "ran"
  if (isPhaseError(phase)) return "crashed"
  if (phase.reason === "disabled-by-config") return "off"
  if (!phase.reason) return "empty"
  if (NOT_RUN_REASONS.includes(phase.reason)) {
    // D-35: a phase refused as a whole stays not-run; one whose detail says other targets were
    // tried and gave no result did run in part, so it is Incomplete.
    return otherTargetsNoResult(phase.detail) > 0 ? "tried" : "not-run"
  }
  // failed (no target answered), auth-failed, unexpected-response, scanner-error, and any reason
  // not in the table: the phase tried and has no result [U-02].
  return "tried"
}

const KNOWN_SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]

function notCompletedNote(count: number): string {
  return count === 1 ? "1 check was not completed" : `${count} checks were not completed`
}

/**
 * @param severities  the severity of every identity finding of the protocol
 * @param incompleteCount  `identity_checks` count of the protocol (0 when absent)
 * @param phase  the protocol's phase record, or null/undefined when there is none
 */
export function identityCardStatus(
  severities: readonly string[],
  incompleteCount: number,
  phase: IdentityPhaseRecord | null | undefined,
): IdentityCardStatus {
  const count = severities.length
  const group = phaseGroup(phase)
  const reason = phase?.reason ?? null
  const invalidConfig = reason === "invalid-config"
  const hasIncomplete = incompleteCount >= 1 && !invalidConfig

  // Label precedence (S1 table, rows 1 to 10).
  let label: IdentityCardLabel
  if (severities.includes("CRITICAL")) label = "Critical" // 1
  else if (severities.includes("HIGH")) label = "At Risk" // 2
  else if (severities.includes("MEDIUM") || severities.some((s) => !KNOWN_SEVERITIES.includes(s))) {
    label = "Needs Review" // 3: MEDIUM, or a severity the page does not know
  } else if (severities.includes("LOW")) label = "Low Risk" // 4
  else if (group === "crashed") label = "Failed" // 5
  else if (hasIncomplete || group === "tried" || group === "empty") label = "Incomplete" // 6
  else if (count > 0) label = "Info only" // 7: only INFO findings
  else if (group === "ran") label = "Ran" // 8
  else if (group === "not-run") label = "Skipped" // 9
  else label = "Not Scanned" // 10: off, or no record

  // Note precedence (S1 table, rows 1 to 5). Rows 1 to 3 show under every label.
  let note: string | null
  if (group === "crashed") note = "the scanner stopped with an error" // 1
  else if (group === "tried") {
    note = reason === "failed" ? "no target answered" : humanSkipReason(reason) // 2
    const others = reason && NOT_RUN_REASONS.includes(reason) ? otherTargetsNoResult(phase?.detail) : 0
    if (others > 0) note += `; ${others} other ${others === 1 ? "target" : "targets"} gave no result` // D-35
  }
  else if (group === "empty") note = "reason not recorded" // 2
  else if (hasIncomplete) note = notCompletedNote(incompleteCount) // 3
  else if (label === "Skipped") note = humanSkipReason(reason) // 4
  else note = null // 5

  return { count, label, note }
}
