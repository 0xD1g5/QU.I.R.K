// Phase 231 D-09 parity gate (vitest half). The pytest half is
// tests/test_qramm_assessment_parity.py; both read
// src/dashboard/src/lib/__fixtures__/qramm-assessment-contract.json, so the
// endpoint, ComplianceMapTab, ScorecardTab and the print page cannot drift
// apart without a red test.
//
// Scenario (frozen in the contract): CVI questions 1-3 answered
// (scanner-measured, score 0.0), all 30 SGRM (self-assessed, 2.0), DPE 61-65
// (self-assessed, 0.0), no ITR (not assessed). Two assessed dimensions score
// 0.0 on purpose (D-07): no surface may read "Not assessed" from a score.
//
// Phase 279 plan 07 (D-10, D-11, D-12): a compliance ROW is told per practice
// AREA. The contract carries expected_area_coverage_status (12 areas) for every
// case and expected_dimension_state (the dimension display state of the
// Scorecard and /print, read from all rows of a dimension).
//
// Selectors used to read each surface's state:
//  - ComplianceMapTab: the table named "QRAMM compliance framework coverage by
//    practice area"; per body row, cell[0] = area number, cell[1] = dimension,
//    cell[2] = Assessment badge text. One badge per practice area.
//  - Print: the .print-section whose h2 is "QRAMM Governance Assessment"; the
//    table after h3 "Dimension Scorecard"; per row cell[0] = dimension,
//    cell[1] span.badge = Assessment chip.
//  - ScorecardTab: the Dimension Summary tbody rows; cell[0] = dimension,
//    cell[4] = Maturity Level, which reads "Not assessed" for an unanswered
//    dimension. The scorecard has no scanner/self split, so it is compared on
//    the Not-assessed set only.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, cleanup, screen, within } from "@testing-library/react"
import { ComplianceMapTab } from "@/components/qramm/ComplianceMapTab"
import { ScorecardTab } from "@/components/qramm/ScorecardTab"
import { QRAMMContext } from "@/context/QRAMMContext"
import type { AnswerState, ScoreResult } from "@/context/QRAMMContext"
import contract from "@/lib/__fixtures__/qramm-assessment-contract.json"
import {
  ASSESSMENT_LABEL,
  QRAMM_COVERAGE_SENTENCE,
  dimensionStateFromRows,
  stateFromCoverageStatus,
  type AssessmentState,
} from "@/lib/qramm-assessment"
import type { QRAMMComplianceMapRow, QRAMMRowCoverageStatus } from "@/types/api"
import { MATURITY_LABEL } from "@/lib/qramm-constants"
import { buildCtx } from "./scorecard-fixtures"

const DIMS = ["CVI", "SGRM", "DPE", "ITR"] as const
type Dim = (typeof DIMS)[number]
const FRAMEWORK_ORDER = ["NIST_PQC", "NSM10", "CNSA2", "ISO27001", "ETSI_QS", "PCI_DSS", "CC", "BSI_TR"]
const STATES: AssessmentState[] = ["scanner-measured", "self-assessed", "not-assessed", "stale"]

const ROWS = contract.rows as QRAMMComplianceMapRow[]
const EXPECTED_STATE = contract.expected_dimension_state as Record<Dim, AssessmentState>
const EXPECTED_AREA_STATUS = contract.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
const AREAS = Object.keys(EXPECTED_AREA_STATUS)

// Phase 234 SCORE-10: the overall, maturity and per-dimension answered counts come from the
// contract (D-14); profile_multiplier is the one neutral value the contract does not carry.
const SCORE: ScoreResult = {
  overall: contract.expected_overall,
  maturity: contract.expected_maturity,
  dimensions: contract.score,
  profile_multiplier: 1.0,
  answered_by_dimension: contract.expected_answered_by_dimension,
  assessed_dimensions: contract.expected_assessed_dimensions,
  dimensions_assessed: contract.expected_dimensions_assessed,
  dimensions_total: contract.expected_dimensions_total,
}

// D-25: a score saved before Phase 234 is the same score with the contract's removed keys gone.
const LEGACY_SCORE = Object.fromEntries(
  Object.entries(SCORE).filter(([k]) => !contract.legacy_score_json.removed_score_keys.includes(k)),
) as unknown as ScoreResult

// ---------------------------------------------------------------------------
// Print page mocks (231-06 pattern)
// ---------------------------------------------------------------------------
let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: true,
  error: null,
}
let qrammReturn: {
  scoreResult: unknown
  complianceRows: unknown
  loading: boolean
  error: string | null
  scoreStale?: boolean
  scoreOverallState?: string | null
} = { scoreResult: null, complianceRows: null, loading: true, error: null }

vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))
vi.mock("@/hooks/useQRAMMPrintData", () => ({ useQRAMMPrintData: () => qrammReturn }))

const SCAN_FIXTURE = {
  meta: { scan_id: "42", scanned_at: "2026-09-13T23:22:00Z", total_endpoints: 1, total_findings: 0 },
  score: {
    score: 61,
    rating: "FAIR",
    rating_cap_reason: null,
    subscores: {
      hygiene: 20,
      modern_tls: 19,
      identity_trust: 10,
      agility_signals: 25,
      data_at_rest: 21,
      data_in_motion: 18,
    },
    drivers: [],
  },
  confidence: { confidence_score: 64, confidence_rating: "LOW", factor_breakdown: {} },
  findings: [],
  certificates: [],
  cbom_components: [],
  roadmap: { nodes: [], edges: [] },
  excluded_cert_count: 0,
  projected_score: null,
  identity_findings: [],
  motion_findings: [],
  dar_findings: [],
}

const fetchSpy = vi.fn()

// The rows the stubbed compliance-map endpoint answers with (ComplianceMapTab reads them via fetchApi).
let mapRows: QRAMMComplianceMapRow[] = ROWS

beforeEach(() => {
  mapRows = ROWS
  fetchSpy.mockReset()
  fetchSpy.mockImplementation(
    async () =>
      new Response(JSON.stringify(mapRows), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
  )
  vi.stubGlobal("fetch", fetchSpy)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  document.body.removeAttribute("data-ready")
})

// ---------------------------------------------------------------------------
// Contract -> context inputs
// ---------------------------------------------------------------------------
function contractCatalog(): Map<number, string> {
  const catalog = new Map<number, string>()
  for (const [qn, dim] of Object.entries(contract.question_dimensions)) catalog.set(Number(qn), dim)
  return catalog
}

function contractAnswers(
  list: Array<{ question_number: number; answer_value: number }> = contract.answers,
): Map<number, AnswerState> {
  const answers = new Map<number, AnswerState>()
  for (const a of list) {
    answers.set(a.question_number, {
      answer_value: a.answer_value as 1 | 2 | 3 | 4,
      suggested_answer: null,
      confirmed_at: "2026-10-24T00:00:00Z",
      evidence_note: "",
    })
  }
  return answers
}

/** Per-dimension answered counts of an answer list, through the contract's question catalog. */
function answeredCounts(list: Array<{ question_number: number }>): Record<Dim, number> {
  const out: Record<Dim, number> = { CVI: 0, SGRM: 0, DPE: 0, ITR: 0 }
  const qd = contract.question_dimensions as Record<string, string>
  for (const a of list) out[qd[String(a.question_number)] as Dim] += 1
  return out
}

/**
 * The contract rows with each PRACTICE AREA's coverage_status replaced (D-10). A pending or stale row
 * carries no relevance; a covered or self-assessed row the base rows hold no score for takes 0.0, the
 * CVI/DPE scenario score (the states are what these tests read, not the values).
 */
function rowsWithAreaStatus(status: Record<string, string>): QRAMMComplianceMapRow[] {
  return ROWS.map((r) => {
    const cs = status[r.practice_area] as QRAMMRowCoverageStatus
    const none = cs === "stale" || cs === "pending" || cs === "n/a"
    return { ...r, coverage_status: cs, relevance_score: none ? null : (r.relevance_score ?? 0) }
  })
}

/** Badge text per area from an area -> coverage_status map. */
function areaLabels(status: Record<string, string>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(status).map(([a, s]) => [a, ASSESSMENT_LABEL[stateFromCoverageStatus(s as QRAMMRowCoverageStatus)]]),
  )
}

// ---------------------------------------------------------------------------
// Surface readers
// ---------------------------------------------------------------------------
async function complianceMapAreas(rows: QRAMMComplianceMapRow[] = ROWS): Promise<Record<string, string>> {
  mapRows = rows
  render(
    <QRAMMContext.Provider value={buildCtx(null)}>
      <ComplianceMapTab />
    </QRAMMContext.Provider>,
  )
  await screen.findByText("Executive Leadership")
  const table = screen.getByRole("table", {
    name: "QRAMM compliance framework coverage by practice area",
  })
  const out: Record<string, string> = {}
  const bodyRows = within(table).getAllByRole("row").filter((r) => within(r).queryAllByRole("cell").length > 0)
  for (const row of bodyRows) {
    const cells = within(row).getAllByRole("cell")
    const dim = cells[1].textContent as Dim
    expect(DIMS).toContain(dim)
    const area = cells[0].querySelector("span")?.textContent ?? ""
    expect(out[area]).toBeUndefined() // one table row per practice area
    out[area] = cells[2].textContent ?? ""
    // A not-assessed area shows a dash in every score cell, never a number (D-10).
    if (out[area] === ASSESSMENT_LABEL["not-assessed"]) {
      for (const c of cells.slice(3)) expect({ area, cell: c.textContent }).toEqual({ area, cell: "—" })
    }
  }
  return out
}

function complianceMapFootnote(): string | null {
  return screen.queryByText(QRAMM_COVERAGE_SENTENCE)?.textContent ?? null
}

// scoreOverallState is the server's SessionRead.score_overall_state, which print consumes
// (234 review IN-03); each case passes the contract's own expected value.
async function renderPrintSection(
  score: ScoreResult = SCORE,
  rows: QRAMMComplianceMapRow[] = ROWS,
  scoreStale = false,
  scoreOverallState: string | null = contract.expected_overall_state,
): Promise<HTMLElement> {
  scanDataReturn = { data: SCAN_FIXTURE, loading: false, error: null }
  qrammReturn = {
    scoreResult: score,
    complianceRows: rows,
    loading: false,
    error: null,
    scoreStale,
    scoreOverallState,
  }
  const { PrintPage } = await import("@/pages/print")
  const { container } = render(<PrintPage />)
  const section = Array.from(container.querySelectorAll<HTMLElement>(".print-section")).find(
    (s) => s.querySelector("h2")?.textContent === "QRAMM Governance Assessment",
  )
  expect(section).toBeTruthy()
  return section!
}

function tableAfter(section: HTMLElement, heading: string): HTMLTableElement {
  const h3 = Array.from(section.querySelectorAll("h3")).find((h) => h.textContent === heading)
  expect(h3).toBeTruthy()
  let el = h3!.nextElementSibling
  while (el && el.tagName !== "TABLE") el = el.nextElementSibling
  expect(el).toBeTruthy()
  return el as HTMLTableElement
}

/** What /print says: the dimension chip per dimension and the chip per practice area (all frameworks). */
async function printReadings(
  score: ScoreResult = SCORE,
  rows: QRAMMComplianceMapRow[] = ROWS,
  scoreStale = false,
  scoreOverallState: string | null = contract.expected_overall_state,
): Promise<{ dims: Record<Dim, string>; areas: Record<string, string[]> }> {
  const section = await renderPrintSection(score, rows, scoreStale, scoreOverallState)
  const trs = Array.from(tableAfter(section, "Dimension Scorecard").querySelectorAll<HTMLTableRowElement>("tbody tr"))
  const dims = {} as Record<Dim, string>
  for (const d of DIMS) {
    const row = trs.find((r) => r.cells[0]?.textContent === d)
    expect(row).toBeTruthy()
    const chip = row!.cells[1].querySelector("span.badge")
    expect(chip).not.toBeNull()
    dims[d] = chip!.textContent ?? ""
  }
  const areas: Record<string, Set<string>> = {}
  for (const detail of Array.from(section.querySelectorAll<HTMLElement>(".qramm-detail-section"))) {
    for (const tr of Array.from(detail.querySelectorAll<HTMLTableRowElement>("tbody tr"))) {
      const area = tr.cells[0].textContent ?? ""
      ;(areas[area] ??= new Set()).add(tr.cells[3].querySelector("span.badge")?.textContent ?? "")
    }
  }
  return { dims, areas: Object.fromEntries(Object.entries(areas).map(([a, s]) => [a, [...s]])) }
}

async function printStates(
  score: ScoreResult = SCORE,
  rows: QRAMMComplianceMapRow[] = ROWS,
  scoreStale = false,
  scoreOverallState: string | null = contract.expected_overall_state,
): Promise<Record<Dim, string>> {
  return (await printReadings(score, rows, scoreStale, scoreOverallState)).dims
}

/**
 * One case, every row surface (D-10, D-11): the Compliance Map badge per area, the /print chip per area
 * and the /print dimension chip per dimension all equal the case's contract expectations.
 */
async function expectRowSurfaces(
  c: { expected_area_coverage_status: Record<string, string>; expected_dimension_state: Record<string, string> },
  score: ScoreResult,
  scoreStale: boolean,
  scoreOverallState: string | null,
): Promise<void> {
  const rows = rowsWithAreaStatus(c.expected_area_coverage_status)
  const want = areaLabels(c.expected_area_coverage_status)
  const mapAreas = await complianceMapAreas(rows)
  expect({ surface: "compliance-map", areas: mapAreas }).toEqual({ surface: "compliance-map", areas: want })
  cleanup()
  const print = await printReadings(score, rows, scoreStale, scoreOverallState)
  expect({ surface: "print", areas: print.areas }).toEqual({
    surface: "print",
    areas: Object.fromEntries(Object.entries(want).map(([a, l]) => [a, [l]])),
  })
  for (const d of DIMS) {
    expect({ dim: d, surface: "print", state: print.dims[d] }).toEqual({
      dim: d,
      surface: "print",
      state: ASSESSMENT_LABEL[c.expected_dimension_state[d] as AssessmentState],
    })
  }
  cleanup()
}

function renderScorecard(
  score: ScoreResult | null = SCORE,
  answers: Map<number, AnswerState> = contractAnswers(),
) {
  render(
    <QRAMMContext.Provider value={buildCtx(score, answers)}>
      <ScorecardTab qnToDim={contractCatalog()} qnToArea={new Map()} />
    </QRAMMContext.Provider>,
  )
}

function scorecardNotAssessed(): Set<string> {
  const out = new Set<string>()
  for (const row of Array.from(document.querySelectorAll<HTMLTableRowElement>("tbody tr"))) {
    const dim = row.cells[0]?.textContent ?? ""
    if (!(DIMS as readonly string[]).includes(dim)) continue
    if (row.cells[4]?.textContent === ASSESSMENT_LABEL["not-assessed"]) out.add(dim)
  }
  return out
}

/** Scorecard Dimension Summary: cell[4] (Maturity Level) text per dimension. */
function scorecardMaturityCells(): Record<Dim, string> {
  const out = {} as Record<Dim, string>
  for (const row of Array.from(document.querySelectorAll<HTMLTableRowElement>("tbody tr"))) {
    const dim = row.cells[0]?.textContent ?? ""
    if ((DIMS as readonly string[]).includes(dim)) out[dim as Dim] = row.cells[4]?.textContent ?? ""
  }
  return out
}

/** Maturity Distribution bucket counts, read from the bar widths (count / 4 * 100%). */
function scorecardBuckets(): Record<number, number> {
  const out: Record<number, number> = {}
  for (const level of [0, 1, 2, 3, 4]) {
    const bar = screen.queryByTestId(`maturity-bar-${level}`) as HTMLElement | null
    out[level] = bar ? Math.round((parseFloat(bar.style.width) / 100) * DIMS.length) : -1
  }
  return out
}

/** Expected buckets: the contract scores of the dimensions that may count toward a maturity level. */
function expectedBuckets(counted: readonly string[]): Record<number, number> {
  const out: Record<number, number> = { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0 }
  const score = contract.score as Record<string, { score: number }>
  // 269-1 UAT: below the CSNP floor (1.0) is "Below Basic" (level 0), as in the overall mapping.
  for (const d of counted) {
    const s = score[d].score
    out[s < 1 ? 0 : Math.min(4, Math.round(s))] += 1
  }
  return out
}

function printOverallRow(section: HTMLElement): string {
  const rows = Array.from(tableAfter(section, "Dimension Scorecard").querySelectorAll<HTMLTableRowElement>("tbody tr"))
  const footer = rows.find((r) => r.textContent?.startsWith("Overall maturity:"))
  expect(footer).toBeTruthy()
  return footer!.textContent ?? ""
}

const NOT_ASSESSED = ASSESSMENT_LABEL["not-assessed"]
const SELF_ASSESSED = ASSESSMENT_LABEL["self-assessed"]
const MATURITY_WORDS = Object.values(MATURITY_LABEL)
// Every overall maturity label (CSNP levels, Indeterminate); "Basic" also catches any sub-floor label.
const OVERALL_MATURITY_WORDS = [...new Set([...MATURITY_WORDS, "Advanced", "Indeterminate"])]

// ---------------------------------------------------------------------------
describe("QRAMM assessed-state parity — Phase 231 D-09 (one contract, every surface)", () => {
  // The title is cited by docs/UAT-SERIES.md (UAT-23-xx) and stays; since Phase 279 plan 07 (D-10) the test
  // checks the state per practice area AND per dimension.
  it("every QRAMM surface agrees with the contract's dimension states", async () => {
    await expectRowSurfaces(contract, SCORE, false, contract.expected_overall_state)
    // The four areas with no answer read Not assessed although CVI and DPE have answers (D-10).
    expect(AREAS.filter((a) => EXPECTED_AREA_STATUS[a] === "pending")).toEqual([
      "1.2", "1.3", "3.2", "3.3", "4.1", "4.2", "4.3",
    ])
    // The dimension state is read from all rows, never the first: CVI and DPE stay assessed.
    for (const d of DIMS) {
      expect({ dim: d, state: dimensionStateFromRows(ROWS, d) }).toEqual({ dim: d, state: EXPECTED_STATE[d] })
    }
  })

  it("every QRAMM surface marks the same dimensions Not assessed", async () => {
    const expected = new Set(DIMS.filter((d) => EXPECTED_STATE[d] === "not-assessed"))
    expect([...expected]).toEqual(["ITR"])

    renderScorecard()
    const scorecard = scorecardNotAssessed()
    expect(screen.getByTestId("maturity-not-assessed").textContent).toBe("1 dimension not assessed")
    cleanup()

    // A dimension is Not assessed on the map when every one of its areas is.
    const mapAreas = await complianceMapAreas()
    const map = new Set(
      DIMS.filter((d) => AREAS.filter((a) => a[0] === String(DIMS.indexOf(d) + 1)).every((a) => mapAreas[a] === NOT_ASSESSED)),
    )
    cleanup()

    const print = await printStates()
    const printSet = new Set(DIMS.filter((d) => print[d] === NOT_ASSESSED))

    expect({ surface: "scorecard", dims: [...scorecard].sort() }).toEqual({
      surface: "scorecard",
      dims: [...expected].sort(),
    })
    expect({ surface: "compliance-map", dims: [...map].sort() }).toEqual({
      surface: "compliance-map",
      dims: [...expected].sort(),
    })
    expect({ surface: "print", dims: [...printSet].sort() }).toEqual({
      surface: "print",
      dims: [...expected].sort(),
    })
  })

  it("the compliance map tab and the print page carry the same coverage sentence", async () => {
    await complianceMapAreas()
    expect(complianceMapFootnote()).toBe(QRAMM_COVERAGE_SENTENCE)
    cleanup()
    const section = await renderPrintSection()
    expect(section.querySelector(".qramm-footnote")?.textContent).toBe(QRAMM_COVERAGE_SENTENCE)
  })

  it("print composition counts match the contract rows", async () => {
    const section = await renderPrintSection()
    const table = tableAfter(section, "Compliance Framework Coverage")
    const trs = Array.from(table.querySelectorAll<HTMLTableRowElement>("tbody tr"))
    expect(trs).toHaveLength(FRAMEWORK_ORDER.length)
    FRAMEWORK_ORDER.forEach((fw, i) => {
      const counts: Record<AssessmentState, number> = {
        "scanner-measured": 0,
        "self-assessed": 0,
        "not-assessed": 0,
        stale: 0,
      }
      for (const row of ROWS) {
        if (row.framework === fw) counts[stateFromCoverageStatus(row.coverage_status)] += 1
      }
      const cells = Array.from(trs[i].cells).slice(1).map((c) => c.textContent)
      expect({ fw, cells }).toEqual({ fw, cells: STATES.map((s) => String(counts[s])) })
      // D-12: each framework adds up to 12 and a pending area is only in the Not assessed count.
      expect(cells.reduce((n, c) => n + Number(c), 0)).toBe(12)
      expect(Number(cells[2])).toBe(AREAS.filter((a) => EXPECTED_AREA_STATUS[a] === "pending").length)
      expect(Number(cells[0])).toBe(AREAS.filter((a) => EXPECTED_AREA_STATUS[a] === "covered").length)
      expect(Number(cells[1])).toBe(AREAS.filter((a) => EXPECTED_AREA_STATUS[a] === "self-assessed").length)
    })
  })

  it("the contract's dimension states are the state of their areas' rows (any stale, else first assessed)", () => {
    const rank = (s: AssessmentState) => s
    for (const d of DIMS) {
      const areaStates = AREAS.filter((a) => a[0] === String(DIMS.indexOf(d) + 1)).map((a) =>
        stateFromCoverageStatus(EXPECTED_AREA_STATUS[a]),
      )
      const expected: AssessmentState = areaStates.includes("stale")
        ? "stale"
        : (areaStates.find((s) => s !== "not-assessed") ?? "not-assessed")
      expect({ dim: d, state: rank(expected) }).toEqual({ dim: d, state: EXPECTED_STATE[d] })
    }
  })
  // -------------------------------------------------------------------------
  // Phase 234 SCORE-10 (D-14, D-15, D-23, D-25): the shared contract's overall,
  // stale and legacy cases. The pytest half asserts the same keys on the API.
  // -------------------------------------------------------------------------
  it("the scorecard and the print page show the contract's overall and N of 4 assessed", async () => {
    const overall = contract.expected_overall.toFixed(2)
    const nOf4 = `${contract.expected_dimensions_assessed} of ${contract.expected_dimensions_total} dimensions assessed`

    renderScorecard()
    expect({
      overall: screen.queryByTestId("qramm-overall")?.textContent ?? null,
      maturity: screen.queryByTestId("qramm-overall-maturity")?.textContent ?? null,
      assessed: screen.queryByTestId("qramm-dimensions-assessed")?.textContent ?? null,
    }).toEqual({ overall, maturity: contract.expected_maturity, assessed: nOf4 })
    expect(screen.queryByTestId("qramm-score-stale")).toBeNull()
    cleanup()

    const section = await renderPrintSection()
    expect(printOverallRow(section)).toBe(
      `Overall maturity: ${contract.expected_maturity} (${overall}) — ${nOf4}`,
    )
  })

  it("a stale saved score reads Stale on every QRAMM surface, never Self-assessed", async () => {
    const sc = contract.stale_case
    const expectedState = sc.expected_dimension_state as Record<Dim, AssessmentState>
    const staleDims = DIMS.filter((d) => expectedState[d] === "stale")
    expect(staleDims).toEqual(["ITR"])
    const staleLabel = ASSESSMENT_LABEL[expectedState.ITR]
    expect({ twin: "ASSESSMENT_LABEL.stale", label: staleLabel }).toEqual({
      twin: "ASSESSMENT_LABEL.stale",
      label: expect.any(String),
    })

    // The score was saved against answers_before_score; answers_after_score arrived later.
    const scoredCounts = answeredCounts(sc.answers_before_score)
    const staleScore: ScoreResult = { ...SCORE, answered_by_dimension: scoredCounts }
    const live = contractAnswers([...sc.answers_before_score, ...sc.answers_after_score])

    renderScorecard(staleScore, live)
    // Phase 234 review D-27 (CR-01): the overall of a stale score is stale too; it never reads
    // as a maturity level or as "N of 4 dimensions assessed" (ITR is live-assessed now).
    expect({
      surface: "scorecard",
      overall: screen.queryByTestId("qramm-overall")?.textContent ?? null,
      maturity: screen.queryByTestId("qramm-overall-maturity")?.textContent ?? null,
      assessed: screen.queryByTestId("qramm-dimensions-assessed")?.textContent ?? null,
    }).toEqual({ surface: "scorecard", overall: sc.expected_overall_label, maturity: null, assessed: null })
    const cells = scorecardMaturityCells()
    expect({ surface: "scorecard", ITR: cells.ITR }).toEqual({ surface: "scorecard", ITR: staleLabel })
    expect(Object.values(cells)).not.toContain(SELF_ASSESSED)
    expect(screen.queryByTestId("qramm-score-stale")).not.toBeNull()
    expect({ surface: "scorecard", buckets: scorecardBuckets() }).toEqual({
      surface: "scorecard",
      buckets: expectedBuckets(DIMS.filter((d) => expectedState[d] !== "stale" && expectedState[d] !== "not-assessed")),
    })
    cleanup()

    const rows = rowsWithAreaStatus(sc.expected_area_coverage_status)
    const staleSection = await renderPrintSection(
      staleScore, rows, sc.expected_score_stale, sc.expected_overall_state,
    )
    const staleOverall = printOverallRow(staleSection)
    expect(staleOverall).toBe(`Overall maturity: ${sc.expected_overall_label}`)
    for (const word of OVERALL_MATURITY_WORDS) expect(staleOverall).not.toContain(word)
    expect(staleOverall).not.toContain("dimensions assessed")
    cleanup()
    await expectRowSurfaces(sc, staleScore, sc.expected_score_stale, sc.expected_overall_state)
    const mapAreas = await complianceMapAreas(rows)
    for (const a of ["4.1", "4.2", "4.3"]) expect({ area: a, label: mapAreas[a] }).toEqual({ area: a, label: staleLabel })
    for (const a of ["4.1", "4.2", "4.3"]) expect(mapAreas[a]).not.toBe(SELF_ASSESSED)
  })

  it("a score saved before the upgrade shows Recalculate instead of an overall maturity level", async () => {
    const lg = contract.legacy_score_json
    const expectedState = lg.expected_dimension_state as Record<Dim, AssessmentState>
    const label = lg.expected_overall_label
    expect(LEGACY_SCORE).not.toHaveProperty("answered_by_dimension")

    renderScorecard(LEGACY_SCORE, contractAnswers(lg.answers))
    expect(screen.queryByTestId("qramm-overall")?.textContent ?? null).toBe(label)
    expect(screen.queryByTestId("qramm-overall-maturity")).toBeNull()
    expect(screen.queryByTestId("qramm-dimensions-assessed")).toBeNull()
    const cells = scorecardMaturityCells()
    for (const d of DIMS) {
      expect({ dim: d, surface: "scorecard", state: cells[d] }).toEqual({
        dim: d,
        surface: "scorecard",
        state: ASSESSMENT_LABEL[expectedState[d]],
      })
    }
    for (const word of [...MATURITY_WORDS, SELF_ASSESSED]) expect(Object.values(cells)).not.toContain(word)
    expect({ surface: "scorecard", buckets: scorecardBuckets() }).toEqual({
      surface: "scorecard",
      buckets: { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0 },
    })
    cleanup()

    const rows = rowsWithAreaStatus(lg.expected_area_coverage_status)
    const section = await renderPrintSection(LEGACY_SCORE, rows, lg.expected_score_stale, lg.expected_overall_state)
    const overallRow = printOverallRow(section)
    expect(overallRow).toContain(label)
    for (const word of MATURITY_WORDS) expect(overallRow).not.toContain(word)
    cleanup()
    await expectRowSurfaces(lg, LEGACY_SCORE, lg.expected_score_stale, lg.expected_overall_state)
    const print = await printStates(LEGACY_SCORE, rows, lg.expected_score_stale, lg.expected_overall_state)
    for (const d of DIMS) expect(print[d]).not.toBe(SELF_ASSESSED)
  })

  it("the overall maturity label comes from the shared mapping, so a mean below 1.0 never reads Basic", async () => {
    // Phase 234 review D-31 (WR-05): a score persisted before the fix stored maturity "Basic" for
    // its 0.67 mean. Both surfaces derive the label from the overall through the contract's one
    // mapping, so they read the contract's expected_maturity, never the stale stored word.
    expect(contract.expected_overall).toBeLessThan(1)
    const persisted: ScoreResult = { ...SCORE, maturity: "Basic" }
    renderScorecard(persisted)
    expect(screen.queryByTestId("qramm-overall-maturity")?.textContent ?? null).toBe(
      contract.expected_maturity,
    )
    cleanup()
    const section = await renderPrintSection(persisted)
    const overallRow = printOverallRow(section)
    expect(overallRow.startsWith(`Overall maturity: ${contract.expected_maturity} (`)).toBe(true)
  })

  it("a saved score with non-integer counts reads those dimensions Stale on both twins", () => {
    // Phase 234 review D-31 (IN-04): the pytest half asserts the same case against the API.
    const nc = contract.non_integer_counts_case
    const expectedState = nc.expected_dimension_state as Record<Dim, AssessmentState>
    const counts = nc.answered_by_dimension as unknown as Record<string, number>
    renderScorecard({ ...SCORE, answered_by_dimension: counts }, contractAnswers())
    const cells = scorecardMaturityCells()
    for (const d of DIMS) {
      const stale = expectedState[d] === "stale"
      expect({ dim: d, stale: cells[d] === ASSESSMENT_LABEL.stale }).toEqual({ dim: d, stale })
    }
    expect(cells.ITR).toBe(NOT_ASSESSED)
    expect(Object.values(cells)).not.toContain(SELF_ASSESSED)
    expect(screen.queryByTestId("qramm-overall")?.textContent ?? null).toBe(ASSESSMENT_LABEL.stale)
  })

  it("an answered but unscored session shows no stale dimension", () => {
    // W2: with no score there is nothing to be stale (Python's score_data-is-None branch).
    renderScorecard(null, contractAnswers())
    expect(screen.queryByText(/Stale — recalculate/)).toBeNull()
    expect(screen.queryByTestId("qramm-score-stale")).toBeNull()
    expect(screen.queryByTestId("qramm-overall")).toBeNull()
    const cells = scorecardMaturityCells()
    for (const d of DIMS) expect({ dim: d, cell: cells[d] }).toEqual({ dim: d, cell: "—" })
  })
  it("a saved score missing one dimension's count reads that dimension Stale, never Self-assessed", () => {
    // 234-02 Deviation 2 (T-234-02): a blob that omits a live-answered dimension's count cannot
    // vouch for that dimension's answers; the server reads it stale and so must the TS twin.
    const counts = { ...contract.expected_answered_by_dimension } as Record<string, number>
    delete counts.SGRM
    renderScorecard({ ...SCORE, answered_by_dimension: counts }, contractAnswers())
    const cells = scorecardMaturityCells()
    expect({ dim: "SGRM", cell: cells.SGRM }).toEqual({ dim: "SGRM", cell: ASSESSMENT_LABEL.stale })
    expect(Object.values(cells)).not.toContain(SELF_ASSESSED)
    expect(cells.ITR).toBe(NOT_ASSESSED)
    expect(screen.queryByTestId("qramm-score-stale")).not.toBeNull()
  })
  // Phase 257 D-26 / D-27 (SCORE-21): the pytest half asserts the same cases against the real API.
  it("a changed answer value with unchanged counts reads Stale on every QRAMM surface", async () => {
    const cv = contract.changed_value_case
    const expectedState = cv.expected_dimension_state as Record<Dim, AssessmentState>
    expect(DIMS.filter((d) => expectedState[d] === "stale")).toEqual(["SGRM"])
    // The score was saved against answers_before_score, with its answer values persisted.
    const scored: ScoreResult = {
      ...SCORE,
      answered_by_dimension: answeredCounts(cv.answers_before_score),
      answers_by_dimension: cv.expected_answers_by_dimension,
    }
    const live = contractAnswers([...cv.answers_before_score, ...cv.answers_after_score])
    // The counts really are unchanged: only the values can notice the change.
    expect(answeredCounts([...live.keys()].map((question_number) => ({ question_number })))).toEqual(
      scored.answered_by_dimension,
    )

    renderScorecard(scored, live)
    const cells = scorecardMaturityCells()
    for (const d of DIMS) {
      const stale = expectedState[d] === "stale"
      expect({ dim: d, stale: cells[d] === ASSESSMENT_LABEL.stale }).toEqual({ dim: d, stale })
    }
    expect(cells.ITR).toBe(NOT_ASSESSED)
    expect(cells.SGRM).not.toBe(SELF_ASSESSED)
    expect(screen.queryByTestId("qramm-score-stale")).not.toBeNull()
    expect(screen.queryByTestId("qramm-overall")?.textContent ?? null).toBe(cv.expected_overall_label)
    expect(screen.queryByTestId("qramm-overall-maturity")).toBeNull()
    cleanup()

    const rows = rowsWithAreaStatus(cv.expected_area_coverage_status)
    const section = await renderPrintSection(scored, rows, cv.expected_score_stale, cv.expected_overall_state)
    expect(printOverallRow(section)).toBe(`Overall maturity: ${cv.expected_overall_label}`)
    cleanup()
    await expectRowSurfaces(cv, scored, cv.expected_score_stale, cv.expected_overall_state)
  })

  it("a score saved without answer values keeps the count rule (legacy_counts_only_case)", () => {
    const lc = contract.legacy_counts_only_case
    const expectedState = lc.expected_dimension_state as Record<Dim, AssessmentState>
    const scored: ScoreResult = { ...SCORE, answered_by_dimension: answeredCounts(lc.answers) }
    expect(scored).not.toHaveProperty("answers_by_dimension")
    renderScorecard(scored, contractAnswers([...lc.answers, ...lc.answers_after_score]))
    const cells = scorecardMaturityCells()
    expect(Object.values(cells)).not.toContain(ASSESSMENT_LABEL.stale)
    expect(cells.ITR).toBe(ASSESSMENT_LABEL[expectedState.ITR])
    expect(screen.queryByTestId("qramm-score-stale")).toBeNull()
    expect(screen.queryByTestId("qramm-overall-maturity")?.textContent ?? null).toBe(contract.expected_maturity)
  })

  it("a saved score with non-integer answer values reads those dimensions Stale on both twins", () => {
    const nv = contract.non_integer_answer_values_case
    const expectedState = nv.expected_dimension_state as Record<Dim, AssessmentState>
    const scored = {
      ...SCORE,
      answers_by_dimension: nv.answers_by_dimension,
    } as unknown as ScoreResult
    renderScorecard(scored, contractAnswers())
    const cells = scorecardMaturityCells()
    for (const d of DIMS) {
      const stale = expectedState[d] === "stale"
      expect({ dim: d, stale: cells[d] === ASSESSMENT_LABEL.stale }).toEqual({ dim: d, stale })
    }
    expect(Object.values(cells)).not.toContain(SELF_ASSESSED)
    expect(screen.queryByTestId("qramm-overall")?.textContent ?? null).toBe(ASSESSMENT_LABEL.stale)
  })
})

// Phase 279 plan 07 (D-10, D-11, D-12): the two contract cases that need the per-area rule. The
// pytest half asserts the same cases against the real endpoint.
describe("QRAMM assessed-state parity — Phase 279 D-10 (state per practice area)", () => {
  it("only the unanswered first area of an assessed dimension reads Not assessed (first_area_unanswered_case)", async () => {
    const fa = contract.first_area_unanswered_case
    const state = fa.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    expect([state["1.1"], state["1.2"], state["2.1"], state["2.2"], state["2.3"]]).toEqual([
      "pending", "covered", "pending", "self-assessed", "self-assessed",
    ])
    await expectRowSurfaces(fa, SCORE, fa.expected_score_stale, fa.expected_overall_state)
    // /print keeps SGRM Self-assessed although its first area is pending (D-12), and no (not assessed)
    // line shows on the SGRM or CVI radar labels.
    const rows = rowsWithAreaStatus(state)
    expect(dimensionStateFromRows(rows, "SGRM")).toBe("self-assessed")
    expect(dimensionStateFromRows(rows, "CVI")).toBe("scanner-measured")
    const section = await renderPrintSection(SCORE, rows, false, fa.expected_overall_state)
    const svg = section.querySelector("svg.qramm-radar")!
    const second = (dim: string) =>
      Array.from(svg.querySelectorAll("text"))
        .find((tx) => tx.querySelector("tspan")?.textContent === dim)
        ?.querySelectorAll("tspan")[1]?.textContent
    expect(second("SGRM")).toBeUndefined()
    expect(second("CVI")).toBeUndefined()
    expect(second("DPE")).toBe("(not assessed)")
    expect(second("ITR")).toBe("(not assessed)")
  })

  it("a stale dimension keeps Not assessed for its unanswered areas (stale_area_case)", async () => {
    const sa = contract.stale_area_case
    const state = sa.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    expect([state["4.1"], state["4.2"], state["4.3"]]).toEqual(["stale", "pending", "pending"])
    const staleScore: ScoreResult = { ...SCORE, answered_by_dimension: answeredCounts(sa.answers_before_score) }
    await expectRowSurfaces(sa, staleScore, sa.expected_score_stale, sa.expected_overall_state)
    // A dimension with one stale row is stale on /print, whatever its other rows say.
    expect(dimensionStateFromRows(rowsWithAreaStatus(state), "ITR")).toBe("stale")
  })

  it("the Scorecard keeps its per-dimension rule: the same answers as the contract still read per dimension", () => {
    const fa = contract.first_area_unanswered_case
    const expectedState = fa.expected_dimension_state as Record<Dim, AssessmentState>
    const answers = contractAnswers(fa.answers)
    const scored: ScoreResult = { ...SCORE, answered_by_dimension: answeredCounts(fa.answers) }
    renderScorecard(scored, answers)
    const notAssessed = scorecardNotAssessed()
    expect([...notAssessed].sort()).toEqual(DIMS.filter((d) => expectedState[d] === "not-assessed").sort())
    expect(notAssessed.has("SGRM")).toBe(false)
    expect(notAssessed.has("CVI")).toBe(false)
  })

  it("the contract's question -> practice area map is the catalog's and covers all twelve areas", () => {
    const qa = contract.question_practice_areas as Record<string, string>
    expect(Object.keys(qa)).toHaveLength(120)
    expect([...new Set(Object.values(qa))].sort()).toEqual([...AREAS].sort())
    const qd = contract.question_dimensions as Record<string, string>
    for (const [qn, area] of Object.entries(qa)) {
      expect({ qn, dim: qd[qn] }).toEqual({ qn, dim: DIMS[Number(area[0]) - 1] })
    }
  })
})

// ---------------------------------------------------------------------------
// Phase 279 plan 08 (D-22, D-25, U-06): why a dimension score is 0. One sentence on the Scorecard,
// /print and the Compliance Map, naming the unanswered areas of the dimensions whose score it
// explains (assessed, not stale, an area with no answer), and shown nowhere else.
// ---------------------------------------------------------------------------
const ZERO_PREFIX = "Unanswered practice areas count as 0 and set their dimension's score to 0: "
const zeroSentence = (areas: string) => `${ZERO_PREFIX}${areas}.`

const ALL_ANSWERED: Record<string, QRAMMRowCoverageStatus> = {
  "1.1": "covered", "1.2": "covered", "1.3": "covered",
  "2.1": "self-assessed", "2.2": "self-assessed", "2.3": "self-assessed",
  "3.1": "self-assessed", "3.2": "self-assessed", "3.3": "self-assessed",
  "4.1": "self-assessed", "4.2": "self-assessed", "4.3": "self-assessed",
}
const withStatus = (over: Record<string, QRAMMRowCoverageStatus>) => ({ ...ALL_ANSWERED, ...over })
const ALL_PENDING = Object.fromEntries(AREAS.map((a) => [a, "pending"])) as Record<string, QRAMMRowCoverageStatus>

/** Live answers that make every area not pending answered (one value 3 per question). */
function answersForAreas(status: Record<string, string>): Map<number, AnswerState> {
  const qa = contract.question_practice_areas as Record<string, string>
  const list = Object.entries(qa)
    .filter(([, area]) => status[area] !== "pending")
    .map(([qn]) => ({ question_number: Number(qn), answer_value: 3 }))
  return contractAnswers(list)
}

function scorecardSentences(): string[] {
  return screen.queryAllByTestId("qramm-unanswered-areas").map((e) => e.textContent ?? "")
}

/** What each surface says for one session: the sentence text, or null when it is not shown. */
async function zeroSentenceOnSurfaces(opts: {
  status: Record<string, QRAMMRowCoverageStatus>
  score?: ScoreResult | null
  scoredAnswers?: Map<number, AnswerState>
  liveAnswers?: Map<number, AnswerState>
  rows?: QRAMMComplianceMapRow[]
  questionsError?: boolean
  scoreStale?: boolean
}): Promise<{ scorecard: string | null; map: string | null; print: string | null }> {
  const rows = opts.rows ?? rowsWithAreaStatus(opts.status)
  const live = opts.liveAnswers ?? answersForAreas(opts.status)
  const scored = opts.scoredAnswers ?? live
  const base = opts.score === undefined ? SCORE : opts.score
  const catalog = contractCatalog()
  const score =
    base == null
      ? null
      : {
          ...base,
          answered_by_dimension: Object.fromEntries(
            DIMS.map((d) => [d, [...scored].filter(([qn]) => catalog.get(qn) === d).length]),
          ),
        }
  const one = (list: string[]) => {
    expect(list.length).toBeLessThanOrEqual(1)
    return list[0] ?? null
  }
  render(
    <QRAMMContext.Provider value={buildCtx(score, live)}>
      <ScorecardTab
        qnToDim={catalog}
        qnToArea={new Map(Object.entries(contract.question_practice_areas).map(([q, a]) => [Number(q), a as string]))}
        questionsError={opts.questionsError}
      />
    </QRAMMContext.Provider>,
  )
  const scorecard = one(scorecardSentences())
  cleanup()

  mapRows = rows
  render(
    <QRAMMContext.Provider value={buildCtx(null)}>
      <ComplianceMapTab />
    </QRAMMContext.Provider>,
  )
  await screen.findByText("Executive Leadership")
  const map = one(scorecardSentences())
  cleanup()

  let print: string | null = null
  if (score != null) {
    const section = await renderPrintSection(score, rows, opts.scoreStale ?? false, "current")
    print = one(Array.from(section.querySelectorAll('[data-testid="qramm-unanswered-areas"]')).map((e) => e.textContent ?? ""))
    cleanup()
  }
  return { scorecard, map, print }
}

describe("QRAMM why a score is 0 — Phase 279 D-22/D-25 (one sentence, three surfaces)", () => {
  it("the contract scenario names 1.2, 1.3, 3.2, 3.3 on all three surfaces", async () => {
    const got = await zeroSentenceOnSurfaces({ status: contract.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>, rows: ROWS })
    const want = zeroSentence("1.2, 1.3, 3.2, 3.3")
    expect(got).toEqual({ scorecard: want, map: want, print: want })
  })

  it("lists areas of several dimensions in numeric order (first_area_unanswered_case)", async () => {
    const status = contract.first_area_unanswered_case.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    const want = zeroSentence("1.1, 1.3, 2.1")
    expect(await zeroSentenceOnSurfaces({ status })).toEqual({ scorecard: want, map: want, print: want })
  })

  it("one unanswered area gives the same sentence for one area", async () => {
    const want = zeroSentence("2.2")
    expect(await zeroSentenceOnSurfaces({ status: withStatus({ "2.2": "pending" }) })).toEqual({
      scorecard: want, map: want, print: want,
    })
  })

  it("several areas of one dimension are joined by a comma and a space", async () => {
    const want = zeroSentence("2.2, 2.3")
    expect(await zeroSentenceOnSurfaces({ status: withStatus({ "2.2": "pending", "2.3": "pending" }) })).toEqual({
      scorecard: want, map: want, print: want,
    })
  })

  it("names only the areas of dimensions whose score it explains: a stale dimension's pending areas are left out (stale_area_case)", async () => {
    const sa = contract.stale_area_case
    const status = sa.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    const live = contractAnswers([...sa.answers_before_score, ...sa.answers_after_score])
    const scored = contractAnswers(sa.answers_before_score)
    const want = zeroSentence("1.2, 1.3, 3.2, 3.3")
    expect(await zeroSentenceOnSurfaces({ status, liveAnswers: live, scoredAnswers: scored, scoreStale: true })).toEqual({
      scorecard: want, map: want, print: want,
    })
  })

  it("is hidden when every area is answered", async () => {
    expect(await zeroSentenceOnSurfaces({ status: ALL_ANSWERED })).toEqual({ scorecard: null, map: null, print: null })
  })

  it("is hidden when only a wholly unanswered dimension has unanswered areas", async () => {
    const status = withStatus({ "4.1": "pending", "4.2": "pending", "4.3": "pending" })
    expect(await zeroSentenceOnSurfaces({ status })).toEqual({ scorecard: null, map: null, print: null })
  })

  it("does not blame an unanswered area when the zero comes from the answers", async () => {
    // Every area answered, every dimension scored 0 (a score the answers alone produced): no area to name.
    const zeroScore: ScoreResult = {
      ...SCORE,
      dimensions: Object.fromEntries(DIMS.map((d) => [d, { score: 0, weighted: 0 }])),
    }
    expect(await zeroSentenceOnSurfaces({ status: ALL_ANSWERED, score: zeroScore })).toEqual({
      scorecard: null, map: null, print: null,
    })
    // ... and with one dimension unanswered in one area, only that area is named, never the others.
    const want = zeroSentence("3.3")
    expect(await zeroSentenceOnSurfaces({ status: withStatus({ "3.3": "pending" }), score: zeroScore })).toEqual({
      scorecard: want, map: want, print: want,
    })
  })

  it("is hidden for an unscored session", async () => {
    const status = contract.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    const unscoredRows = rowsWithAreaStatus(status).map((r) => ({ ...r, relevance_score: null }))
    expect(await zeroSentenceOnSurfaces({ status, score: null, rows: unscoredRows })).toEqual({
      scorecard: null, map: null, print: null,
    })
  })

  it("is hidden when nothing is answered", async () => {
    const rows = rowsWithAreaStatus(ALL_PENDING)
    expect(await zeroSentenceOnSurfaces({ status: ALL_PENDING, score: null, rows })).toEqual({
      scorecard: null, map: null, print: null,
    })
    // Even with a score object in hand, no dimension is assessed.
    expect(await zeroSentenceOnSurfaces({ status: ALL_PENDING })).toEqual({ scorecard: null, map: null, print: null })
  })

  it("is hidden on the Scorecard when the catalog failed to load", async () => {
    const status = contract.expected_area_coverage_status as Record<string, QRAMMRowCoverageStatus>
    const got = await zeroSentenceOnSurfaces({ status, rows: ROWS, questionsError: true })
    expect(got.scorecard).toBeNull()
    expect(got.map).toBe(zeroSentence("1.2, 1.3, 3.2, 3.3"))
  })
})
