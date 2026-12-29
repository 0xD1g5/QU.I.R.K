// Phase 235.3 COVTRUTH-04 / D-09 — exactly one place maps a phase record to empty-state text;
// pages never hand-write reason copy. Pure functions, no React: the returned strings are rendered
// by callers as React text children only (never as HTML).

import type { ScanCoverageResponse } from "@/types/api"

/**
 * Advisory (Skipped, not Failed) error categories. Mirrors
 * quirk/scanner/target_outcome.py COVERAGE_SKIP_ADVISORY_CATEGORIES, the source of truth.
 */
export const COVERAGE_SKIP_ADVISORY_CATEGORIES: readonly string[] = [
  "missing_extra",
  "missing_binary",
  "internal_target_refused",
  "auth_failed",
  "missing_credentials",
  "targets_unreachable",
  "unexpected_response", // 238 D-09; mirror of target_outcome.py
  "scanner_error", // 246 review WR-04; mirror of target_outcome.py
  "invalid_input", // 247 D-11; mirror of target_outcome.py
]

const HUMAN_REASON: Record<string, string> = {
  "internal-target-refused": "internal targets refused by server policy",
  "missing-credentials": "missing credentials",
  "auth-failed": "credentials rejected",
  // C-WR-04: "failed" has two writers, so the bare wording claims no cause.
  failed: "failed or no target answered",
  "unexpected-response": "a target answered with something other than the expected document",
  // 246 review WR-04: QUIRK's own probe library failed; claims nothing about the target.
  "scanner-error": "a target could not be assessed (scanner error)",
  // 247 D-11: refused before any probe; a config fact, advisory-only.
  "invalid-config": "an entry was refused as invalid configuration (never probed)",
  // 268 D-16: plain wording for the four reasons that used to render as slugs.
  "disabled-by-config": "not enabled in this scan's configuration",
  // 268 D-16
  "missing-extra": "an optional QUIRK component is not installed",
  // 268 D-16
  "missing-binary": "a required tool is not installed",
  // 268 D-16
  "no-eligible-targets": "no targets were configured for it",
}

/**
 * C-WR-04: run_scan._classify_connector_outcomes writes reason "failed" with a
 * detail of this shape when every target was unreachable (D-03). Every other
 * "failed" row comes from PhaseRecorder.record_failed, written when the phase
 * itself raised, with the exception text as the detail. The Python side's
 * contract test (tests/test_scan_coverage_api.py) reads this regex from this
 * file and checks it against the real detail.
 */
export const NO_TARGET_ANSWERED_DETAIL = /^\d+ of \d+ targets did not answer\b/

/**
 * Phase 279 review WR-01 (D-35): run_scan._classify_connector_outcomes writes this clause into the
 * detail of a skipped phase when some targets failed for the chosen reason and others did not
 * answer for other reasons: "1 of 3 targets were refused by ... (2 more did not answer for other
 * reasons): ...". Config entries refused as invalid never count in it (they were never probed).
 * Group 1 is the number of other targets. The Python contract test
 * (tests/test_scan_coverage_api.py) reads this regex from this file and checks it against the
 * real detail, and against the details of a phase refused as a whole.
 */
export const OTHER_TARGETS_NO_RESULT_DETAIL = /^\d+ of \d+ targets [^:]*?\((\d+) more did not answer for other reasons\)/

/** The number of other targets that gave no result, or 0 when the detail does not say. */
export function otherTargetsNoResult(detail: string | null | undefined): number {
  const m = detail ? OTHER_TARGETS_NO_RESULT_DETAIL.exec(detail) : null
  return m ? Number(m[1]) : 0
}

/** True when a phase record is a phase that raised, not a skip. */
export function isPhaseError(p: { reason: string | null; detail: string | null }): boolean {
  return p.reason === "failed" && !(p.detail && NO_TARGET_ANSWERED_DETAIL.test(p.detail))
}

/**
 * Per-target outcome kinds. Mirrors quirk/scanner/target_outcome.py OUTCOME_KINDS. run_scan.py
 * names each target in a skip detail as `<target> (<kind>: <detail>)` or `<target> (<kind>)`.
 */
export const TARGET_OUTCOME_KINDS: readonly string[] = [
  "answered",
  "refused",
  "missing_credentials",
  "auth_failed",
  "unexpected_response",
  "scanner_error",
  "unreachable",
  "invalid_config", // 247 D-11
]

const KIND_ALT = TARGET_OUTCOME_KINDS.join("|")
const KIND_WITH_DETAIL = new RegExp(`\\((?:${KIND_ALT}): `, "g")
const BARE_KIND = new RegExp(`\\((${KIND_ALT})\\)`, "g")
/** The backend lead clause: "<k> of <N> targets <phrase>", up to " (" or ":". */
const TARGETS_LEAD = /^\d+ of \d+ targets ([^:(]+?)(?: \(|:|$)/

/**
 * 238 UI review fix 1 (237 lesson 2): user-facing text never shows a per-target outcome code.
 * `(<kind>: <detail>)` becomes `(<detail>)`; a bare `(<kind>)` reads as words.
 */
function humanDetail(detail: string): string {
  return detail
    .replace(KIND_WITH_DETAIL, "(")
    .replace(BARE_KIND, (_m, kind: string) => `(${kind.replace(/_/g, " ")})`)
}

/** One phase record as empty-state text: "Failed: ..." for a phase error, else "Skipped: ...". */
export function phaseRecordText(p: { label: string; reason: string | null; detail: string | null }): string {
  const detail = p.detail ? humanDetail(p.detail) : p.detail
  if (isPhaseError(p)) {
    const base = `Failed: the scanner stopped with an error (${p.label})`
    return detail ? `${base} — ${detail}` : base
  }
  const human = p.reason === "failed" ? "no target answered" : humanSkipReason(p.reason)
  // When the detail's lead clause already says what the human reason says, say it once.
  const lead = detail ? TARGETS_LEAD.exec(detail)?.[1]?.trim() : undefined
  if (detail && lead && human.includes(lead)) return `Skipped (${p.label}) — ${detail}`
  const base = `Skipped: ${human} (${p.label})`
  return detail ? `${base} — ${detail}` : base
}

/**
 * Phase 268 D-14: the /print Scan Coverage headline counts only phases that should have run.
 * Phases disabled by configuration are reported separately as "not enabled" and never make the
 * section appear. Derived client-side from the phase list (237 IN-03: coverage.py counts only
 * "ran" and "skipped", so a failed phase would otherwise vanish; no payload change).
 */
export function coverageHeadline(
  phases: readonly { status: string; reason: string | null }[],
): { ran: number; skipped: number; failed: number; notEnabled: number; show: boolean; headline: string } {
  let ran = 0
  let skipped = 0
  let failed = 0
  let notEnabled = 0
  for (const p of phases) {
    if (p.status === "ran") ran += 1
    else if (p.reason === "disabled-by-config") notEnabled += 1
    else if (p.status === "skipped") skipped += 1
    else failed += 1
  }
  const headline =
    `${ran} ran / ${skipped} skipped` +
    (failed > 0 ? ` / ${failed} failed` : "") +
    (notEnabled > 0 ? ` / ${notEnabled} not enabled` : "")
  return { ran, skipped, failed, notEnabled, show: skipped + failed > 0, headline }
}

/** Human wording for a skip reason; reasons without a bespoke phrase keep their chip wording. */
export function humanSkipReason(reason: string | null | undefined): string {
  if (!reason) return "unclassified"
  return HUMAN_REASON[reason] ?? reason
}

/**
 * Phase 258 D-06: a coverage-skip ADVISORY row's scan_error_category in plain words, for the
 * merged view's skipped-surfaces list. Mirrors target_outcome.py SKIP_REASON_TO_ADVISORY_CATEGORY
 * (category -> skip reason) so the wording is HUMAN_REASON's, never a second copy. The two
 * environment categories have no skip reason and carry their own phrase.
 */
const CATEGORY_TO_SKIP_REASON: Record<string, string> = {
  internal_target_refused: "internal-target-refused",
  auth_failed: "auth-failed",
  missing_credentials: "missing-credentials",
  targets_unreachable: "failed",
  unexpected_response: "unexpected-response",
  scanner_error: "scanner-error",
  invalid_input: "invalid-config",
}
const ENVIRONMENT_CATEGORY: Record<string, string> = {
  missing_extra: "an optional QUIRK component is not installed on the sensor",
  missing_binary: "a required tool is not installed on the sensor",
}

export function humanSkipCategory(category: string): string {
  const reason = CATEGORY_TO_SKIP_REASON[category]
  if (reason) return humanSkipReason(reason)
  return ENVIRONMENT_CATEGORY[category] ?? category.replace(/_/g, " ")
}

/**
 * Honest empty-state text for a card fed by `phaseNames`. Returns `fallback` when no coverage is
 * recorded, a listed phase is absent, or every listed phase is disabled-by-config.
 */
export function emptyStateFor(
  coverage: ScanCoverageResponse | null | undefined,
  phaseNames: readonly string[],
  fallback: string,
): string {
  if (!coverage || !coverage.recorded) return fallback
  const listed = phaseNames.map(n => coverage.phases.find(p => p.phase_name === n))
  if (listed.length === 0 || listed.some(p => p === undefined)) return fallback
  const phases = listed as NonNullable<(typeof listed)[number]>[]

  const skipped = phases.filter(p => p.status !== "ran" && p.reason !== "disabled-by-config")
  if (skipped.length > 0) {
    return skipped.map(phaseRecordText).join("; ")
  }
  const ran = phases.filter(p => p.status === "ran")
  if (ran.length > 0) return `Ran, 0 results (${ran.map(p => p.label).join(", ")})`
  return fallback
}
