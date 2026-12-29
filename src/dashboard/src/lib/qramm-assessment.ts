// QRAMM assessment-state vocabulary — Phase 231 D-05/D-07/D-09; the one definition every QRAMM surface imports. Python twin: quirk/qramm/assessment_state.py.

import type { QRAMMRowCoverageStatus, QRAMMScoreResponse } from "@/types/api"

// Phase 269 review IN-08: a persisted score is a server-side Dict[str, Any], so check the
// fields the Scorecard and print index (`dimensions[dim].score`, `overall`) before treating it
// as a score. A blob that fails this is never hydrated (Scorecard) and is an error on print.
export function isSavedScoreShape(v: unknown): v is QRAMMScoreResponse {
  if (v == null || typeof v !== "object" || Array.isArray(v)) return false
  const s = v as Record<string, unknown>
  if (!(s.overall === null || typeof s.overall === "number")) return false
  const dims = s.dimensions
  if (dims == null || typeof dims !== "object" || Array.isArray(dims)) return false
  return Object.values(dims as Record<string, unknown>).every((d) => {
    if (d == null || typeof d !== "object") return false
    const score = (d as Record<string, unknown>).score
    return score === null || typeof score === "number"
  })
}

// Phase 234 D-15: "stale" = answers changed after the saved score; never counted as self-assessed or toward a maturity level.
export type AssessmentState = "scanner-measured" | "self-assessed" | "not-assessed" | "stale"

// Mirrors SCANNER_COVERAGE_STATUS 'covered' (quirk/qramm/compliance_map.py); the parity tests catch drift.
export const SCANNER_MEASURED_DIMENSIONS = ["CVI"] as const

// Assessed means at least one answered question (D-07, D-08). Never a score test, never a rounded percentage.
export function isDimensionAssessed(answered: number): boolean {
  return answered >= 1
}

// Row coverage_status -> display state. Anything not explicitly scanner or self-assessed fails closed (T-231-02).
export function stateFromCoverageStatus(
  status: QRAMMRowCoverageStatus | null | undefined,
): AssessmentState {
  switch (status) {
    case "covered":
    case "partial":
      return "scanner-measured"
    case "self-assessed":
      return "self-assessed"
    case "stale":
      return "stale"
    default:
      return "not-assessed"
  }
}

// Phase 257 D-26 (SCORE-21): does one dimension's answer map persisted with the score
// ({str(question_number): answer_value}) match its live answers? Strict keys and values: a persisted
// value that is not a number equal to the live one (a string, a fraction, a boolean, null) never
// matches, and a persisted entry that is not a plain object reads as {}, so an untrusted blob can
// only make a dimension stale (T-234-02). Python twin: assessment_state.score_answer_maps.
export function answerMapsMatch(
  scored: unknown,
  live: Readonly<Record<string, number>> | undefined,
): boolean {
  const s =
    scored != null && typeof scored === "object" && !Array.isArray(scored)
      ? (scored as Record<string, unknown>)
      : {}
  const l = live ?? {}
  const liveKeys = Object.keys(l)
  if (Object.keys(s).length !== liveKeys.length) return false
  return liveKeys.every(
    (k) => Object.prototype.hasOwnProperty.call(s, k) && typeof s[k] === "number" && s[k] === l[k],
  )
}

// Live-answers derivation used by the scorecard: same mapping and precedence as the server's
// row_coverage_status (Phase 234 D-15/D-25, Phase 257 D-26): unanswered -> not-assessed FIRST; then
// a score with no persisted count for this dimension (legacy, or a count missing from the blob) ->
// stale; then a persisted count that differs from the live one -> stale; then, when the score
// persisted its answer values (scoredAnswers given), values that differ from the live ones -> stale
// (same count, a changed answer); then today's mapping. scoredAnswers undefined (a score saved
// before Phase 257) keeps the count comparison as the fallback.
export function dimensionStateFromAnswered(
  dimension: string,
  answered: number,
  scoredAnswered?: number,
  scoreHasCounts = true,
  scoredAnswers?: unknown,
  liveAnswers?: Readonly<Record<string, number>>,
): AssessmentState {
  if (!isDimensionAssessed(answered)) return "not-assessed"
  if (!scoreHasCounts) return "stale"
  if (scoredAnswered !== undefined && scoredAnswered !== answered) return "stale"
  if (scoredAnswers !== undefined && !answerMapsMatch(scoredAnswers, liveAnswers)) return "stale"
  return (SCANNER_MEASURED_DIMENSIONS as readonly string[]).includes(dimension)
    ? "scanner-measured"
    : "self-assessed"
}

// Phase 279 plan 07 (D-12): a dimension's display state from ALL of its compliance rows. Rows of
// one dimension may differ since the state is per practice area (an unanswered area reads Not
// assessed beside answered ones), so the first row says nothing about the dimension. Any stale
// row gives stale; else the first assessed state (scanner-measured or self-assessed); else
// not-assessed, which is also the answer when the dimension has no rows at all.
export function dimensionStateFromRows(
  rows: ReadonlyArray<{ dimension: string; coverage_status?: QRAMMRowCoverageStatus | null }>,
  dimension: string,
): AssessmentState {
  let assessed: AssessmentState | null = null
  for (const row of rows) {
    if (row.dimension !== dimension) continue
    const state = stateFromCoverageStatus(row.coverage_status)
    if (state === "stale") return "stale"
    if (assessed === null && state !== "not-assessed") assessed = state
  }
  return assessed ?? "not-assessed"
}

// Phase 279 D-22, D-25 (QRAMM-23): why a dimension score reads 0. A dimension takes its lowest
// practice area, so one area with no answered question sets the dimension's score to exactly 0.
// The score rule is unchanged; this only explains it. One sentence, the same on the Scorecard,
// /print and the Compliance Map. Areas are listed in numeric order, once each; the same text
// serves one area. Null for none.
export function unansweredAreasSentence(areas: readonly string[]): string | null {
  const unique = [...new Set(areas)]
  if (unique.length === 0) return null
  const key = (a: string) => a.split(".").map((n) => Number(n))
  unique.sort((a, b) => {
    const [a1, a2] = key(a)
    const [b1, b2] = key(b)
    return a1 - b1 || a2 - b2
  })
  return `Unanswered practice areas count as 0 and set their dimension's score to 0: ${unique.join(", ")}.`
}

// The areas the sentence names: unanswered areas of dimensions that are assessed and not stale
// (a stale dimension's score no longer describes its answers; a wholly unanswered dimension shows
// no score at all). `areas` carries one entry per practice area.
export function unansweredAreasInAssessedDimensions(
  areas: ReadonlyArray<{ dimension: string; area: string; answered: boolean }>,
  stateByDimension: Readonly<Record<string, AssessmentState>>,
): string[] {
  const out: string[] = []
  for (const a of areas) {
    if (a.answered) continue
    const state = stateByDimension[a.dimension]
    if (state === "scanner-measured" || state === "self-assessed") out.push(a.area)
  }
  return out
}

// The same list from compliance rows (/print and the Compliance Map): a pending row is an area with
// no answer. Only when some row carries a score (a saved score exists); an unscored session
// explains nothing.
export function unansweredAreasFromRows(
  rows: ReadonlyArray<{
    dimension: string
    practice_area: string
    relevance_score: number | null
    coverage_status?: QRAMMRowCoverageStatus | null
  }>,
): string[] {
  if (!rows.some((r) => typeof r.relevance_score === "number")) return []
  const states: Record<string, AssessmentState> = {}
  for (const d of new Set(rows.map((r) => r.dimension))) states[d] = dimensionStateFromRows(rows, d)
  const byArea = new Map<string, { dimension: string; area: string; answered: boolean }>()
  for (const r of rows) {
    const answered = r.coverage_status !== "pending"
    const seen = byArea.get(r.practice_area)
    byArea.set(r.practice_area, {
      dimension: r.dimension,
      area: r.practice_area,
      answered: (seen?.answered ?? true) && answered,
    })
  }
  return unansweredAreasInAssessedDimensions([...byArea.values()], states)
}

export const ASSESSMENT_LABEL: Record<AssessmentState, string> = {
  "scanner-measured": "Scanner-measured",
  "self-assessed": "Self-assessed",
  "not-assessed": "Not assessed",
  stale: "Stale — recalculate",
}

export const ASSESSMENT_BADGE_VARIANT: Record<AssessmentState, "default" | "outline" | "secondary" | "destructive"> = {
  "scanner-measured": "default",
  "self-assessed": "outline",
  "not-assessed": "secondary",
  // The one existing variant distinct from scanner (default), self-assessed (outline) and not-assessed (secondary): it asks for action.
  stale: "destructive",
}

export const ASSESSMENT_PRINT_CLASS: Record<AssessmentState, "tier-scanner" | "tier-self" | "tier-none"> = {
  "scanner-measured": "tier-scanner",
  "self-assessed": "tier-self",
  "not-assessed": "tier-none",
  stale: "tier-none",
}

export const QRAMM_COVERAGE_SENTENCE =
  'CVI rows are measured from QUIRK scanner evidence; SGRM, DPE and ITR rows show self-assessed answers; any practice area with no answered question reads "Not assessed".'

export function notAssessedCountLabel(n: number): string {
  return n === 1 ? "1 dimension not assessed" : `${n} dimensions not assessed`
}

// Phase 234 D-25: a score saved before answered_by_dimension existed still averages a Not-assessed
// dimension in as 0, so its overall is never shown as a maturity level. TS twin of Python overall_state.
export const RECALCULATE_OVERALL_LABEL = "Recalculate to apply the updated overall"

// Phase 234 review D-27 (CR-01): a current-format score whose answers changed after it was saved.
export const STALE_OVERALL_LABEL = ASSESSMENT_LABEL.stale

export type OverallDisplayState = "current" | "recalculate" | "stale"

// Same precedence as Python overall_state: unscored -> null; no saved counts (legacy) ->
// recalculate; answers changed after the score -> stale; else current. Only "current" may show a
// maturity level or "N of 4 dimensions assessed".
export function overallDisplayState(
  score: { answered_by_dimension?: Record<string, number> | null } | null | undefined,
  stale = false,
): OverallDisplayState | null {
  if (score == null) return null
  const counts = score.answered_by_dimension
  if (!(counts != null && typeof counts === "object")) return "recalculate"
  return stale ? "stale" : "current"
}

// The text shown in place of the overall when it must not read as a maturity level, else null.
export function suppressedOverallLabel(state: OverallDisplayState | null): string | null {
  if (state === "recalculate") return RECALCULATE_OVERALL_LABEL
  if (state === "stale") return STALE_OVERALL_LABEL
  return null
}

// Phase 234 review D-31 (WR-05): the one overall maturity mapping, TS twin of Python
// quirk/qramm/scoring.py OVERALL_MATURITY_LEVELS; both are pinned to the contract fixture's
// overall_maturity_levels. CSNP levels start at Basic = 1.0, so a mean below 1.0 reads
// "Below Basic", never "Basic". Surfaces derive the overall label from the number with this
// mapping, so a label persisted before the fix cannot show.
export const OVERALL_MATURITY_LEVELS: ReadonlyArray<{ min: number; label: string }> = [
  { min: 3.95, label: "Optimizing" },
  { min: 3.5, label: "Advanced" },
  { min: 2.5, label: "Established" },
  { min: 1.5, label: "Developing" },
  { min: 1.0, label: "Basic" },
  { min: 0.0, label: "Below Basic" },
]

export function overallMaturityLabel(overall: number | null | undefined): string {
  if (typeof overall !== "number") return "Indeterminate"
  for (const level of OVERALL_MATURITY_LEVELS) if (overall >= level.min) return level.label
  return OVERALL_MATURITY_LEVELS[OVERALL_MATURITY_LEVELS.length - 1].label
}

// Phase 234 D-23 / D-14: "N of 4 dimensions assessed".
export function dimensionsAssessedLabel(n: number, total: number): string {
  return `${n} of ${total} dimensions assessed`
}
