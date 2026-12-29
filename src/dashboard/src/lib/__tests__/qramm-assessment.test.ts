// Phase 231-03 (QRAMM-18/19, D-05/D-07/D-09) — contract tests for lib/qramm-assessment.ts, the one
// assessment vocabulary ScorecardTab, ComplianceMapTab and the print page import. The coverage
// sentence is hard-coded here once, as the UI-SPEC contract; no other test should retype it.

import { describe, it, expect } from "vitest"
import contract from "@/lib/__fixtures__/qramm-assessment-contract.json"
import {
  ASSESSMENT_BADGE_VARIANT,
  ASSESSMENT_LABEL,
  ASSESSMENT_PRINT_CLASS,
  OVERALL_MATURITY_LEVELS,
  QRAMM_COVERAGE_SENTENCE,
  RECALCULATE_OVERALL_LABEL,
  SCANNER_MEASURED_DIMENSIONS,
  STALE_OVERALL_LABEL,
  dimensionStateFromAnswered,
  dimensionStateFromRows,
  dimensionsAssessedLabel,
  isDimensionAssessed,
  notAssessedCountLabel,
  overallDisplayState,
  overallMaturityLabel,
  stateFromCoverageStatus,
  suppressedOverallLabel,
  unansweredAreasFromRows,
  unansweredAreasInAssessedDimensions,
  unansweredAreasSentence,
} from "@/lib/qramm-assessment"

describe("isDimensionAssessed", () => {
  it("is false for zero answered questions", () => {
    expect(isDimensionAssessed(0)).toBe(false)
  })

  it("is true for exactly one answered question", () => {
    expect(isDimensionAssessed(1)).toBe(true)
  })

  it("is true for a fully answered dimension", () => {
    expect(isDimensionAssessed(30)).toBe(true)
  })
})

describe("stateFromCoverageStatus", () => {
  it("maps covered and partial to scanner-measured", () => {
    expect(stateFromCoverageStatus("covered")).toBe("scanner-measured")
    expect(stateFromCoverageStatus("partial")).toBe("scanner-measured")
  })

  it("maps self-assessed to self-assessed", () => {
    expect(stateFromCoverageStatus("self-assessed")).toBe("self-assessed")
  })

  it("maps stale to stale, not the not-assessed fall-through", () => {
    expect(stateFromCoverageStatus("stale")).toBe("stale")
  })

  it("maps pending, n/a, null and undefined to not-assessed", () => {
    expect(stateFromCoverageStatus("pending")).toBe("not-assessed")
    expect(stateFromCoverageStatus("n/a")).toBe("not-assessed")
    expect(stateFromCoverageStatus(null)).toBe("not-assessed")
    expect(stateFromCoverageStatus(undefined)).toBe("not-assessed")
  })

  it("fails closed on an unknown status string", () => {
    // T-231-02: a value the server should never send must not read as scanner-measured.
    expect(
      stateFromCoverageStatus("bogus" as unknown as Parameters<typeof stateFromCoverageStatus>[0]),
    ).toBe("not-assessed")
  })
})

describe("dimensionStateFromAnswered", () => {
  it("reads CVI as not-assessed with no answers and scanner-measured with one", () => {
    expect(dimensionStateFromAnswered("CVI", 0)).toBe("not-assessed")
    expect(dimensionStateFromAnswered("CVI", 1)).toBe("scanner-measured")
  })

  it("reads answered SGRM, DPE and ITR as self-assessed", () => {
    expect(dimensionStateFromAnswered("SGRM", 1)).toBe("self-assessed")
    expect(dimensionStateFromAnswered("DPE", 2)).toBe("self-assessed")
    expect(dimensionStateFromAnswered("ITR", 30)).toBe("self-assessed")
  })

  it("reads an unanswered ITR as not-assessed", () => {
    expect(dimensionStateFromAnswered("ITR", 0)).toBe("not-assessed")
  })

  it("reads a live count that differs from the saved count as stale", () => {
    expect(dimensionStateFromAnswered("ITR", 30, 0)).toBe("stale")
    expect(dimensionStateFromAnswered("CVI", 3, 2)).toBe("stale")
    expect(dimensionStateFromAnswered("SGRM", 30, 30)).toBe("self-assessed")
    expect(dimensionStateFromAnswered("CVI", 3, 3)).toBe("scanner-measured")
  })

  it("reads every answered dimension of a score without counts as stale", () => {
    expect(dimensionStateFromAnswered("CVI", 3, undefined, false)).toBe("stale")
    expect(dimensionStateFromAnswered("SGRM", 30, undefined, false)).toBe("stale")
  })

  it("keeps an unanswered dimension not-assessed before any stale rule", () => {
    expect(dimensionStateFromAnswered("ITR", 0, undefined, false)).toBe("not-assessed")
    expect(dimensionStateFromAnswered("ITR", 0, 5)).toBe("not-assessed")
  })

  it("treats CVI as the only scanner-measured dimension", () => {
    expect([...SCANNER_MEASURED_DIMENSIONS]).toEqual(["CVI"])
  })
})

describe("vocabulary maps", () => {
  it("labels the three states with the exact UI-SPEC copy", () => {
    expect(ASSESSMENT_LABEL).toEqual({
      "scanner-measured": "Scanner-measured",
      "self-assessed": "Self-assessed",
      "not-assessed": "Not assessed",
      stale: "Stale — recalculate",
    })
  })

  it("maps the three states to Badge variants", () => {
    expect(ASSESSMENT_BADGE_VARIANT).toEqual({
      "scanner-measured": "default",
      "self-assessed": "outline",
      "not-assessed": "secondary",
      stale: "destructive",
    })
  })

  it("maps the three states to print chip classes", () => {
    expect(ASSESSMENT_PRINT_CLASS).toEqual({
      "scanner-measured": "tier-scanner",
      "self-assessed": "tier-self",
      "not-assessed": "tier-none",
      stale: "tier-none",
    })
  })

  it("exports the coverage sentence verbatim", () => {
    expect(QRAMM_COVERAGE_SENTENCE).toBe(
      'CVI rows are measured from QUIRK scanner evidence; SGRM, DPE and ITR rows show self-assessed answers; any practice area with no answered question reads "Not assessed".',
    )
  })
})

describe("overallDisplayState", () => {
  it("is null with no score", () => {
    expect(overallDisplayState(null)).toBeNull()
    expect(overallDisplayState(undefined)).toBeNull()
  })

  it("is recalculate for a score saved without answered_by_dimension", () => {
    expect(overallDisplayState({})).toBe("recalculate")
    expect(overallDisplayState({ answered_by_dimension: null })).toBe("recalculate")
    expect(RECALCULATE_OVERALL_LABEL).toBe("Recalculate to apply the updated overall")
  })

  it("is current for a score that carries answered_by_dimension", () => {
    expect(overallDisplayState({ answered_by_dimension: { CVI: 3, SGRM: 30, DPE: 5, ITR: 0 } })).toBe("current")
  })

  it("is stale for a current-format score whose answers changed after it was saved", () => {
    const counts = { answered_by_dimension: { CVI: 3, SGRM: 30, DPE: 5, ITR: 0 } }
    expect(overallDisplayState(counts, true)).toBe("stale")
    expect(overallDisplayState(counts, false)).toBe("current")
    // A legacy score stays recalculate even when stale (same precedence as Python overall_state).
    expect(overallDisplayState({}, true)).toBe("recalculate")
    expect(overallDisplayState(null, true)).toBeNull()
  })
})

describe("overallMaturityLabel", () => {
  // Phase 234 review D-31 (WR-05): the one overall mapping, shared with Python through the contract.
  it("uses the contract's overall maturity levels, so a mean below 1.0 never reads Basic", () => {
    expect(OVERALL_MATURITY_LEVELS).toEqual(contract.overall_maturity_levels)
    for (const [score, label] of contract.overall_maturity_probes as Array<[number, string]>) {
      expect({ score, label: overallMaturityLabel(score) }).toEqual({ score, label })
    }
    expect(overallMaturityLabel(null)).toBe(contract.overall_maturity_unscored_label)
    expect(overallMaturityLabel(undefined)).toBe(contract.overall_maturity_unscored_label)
  })
})

describe("suppressedOverallLabel", () => {
  it("replaces the overall for recalculate and stale, never for current", () => {
    expect(suppressedOverallLabel("recalculate")).toBe(RECALCULATE_OVERALL_LABEL)
    expect(suppressedOverallLabel("stale")).toBe("Stale — recalculate")
    expect(STALE_OVERALL_LABEL).toBe(ASSESSMENT_LABEL.stale)
    expect(suppressedOverallLabel("current")).toBeNull()
    expect(suppressedOverallLabel(null)).toBeNull()
  })
})

describe("dimensionsAssessedLabel", () => {
  it("reads N of total dimensions assessed", () => {
    expect(dimensionsAssessedLabel(3, 4)).toBe("3 of 4 dimensions assessed")
  })
})

describe("notAssessedCountLabel", () => {
  it("uses the singular for one dimension", () => {
    expect(notAssessedCountLabel(1)).toBe("1 dimension not assessed")
  })

  it("uses the plural for two to four dimensions", () => {
    expect(notAssessedCountLabel(2)).toBe("2 dimensions not assessed")
    expect(notAssessedCountLabel(4)).toBe("4 dimensions not assessed")
  })
})

// Phase 257 D-26 / D-27 (SCORE-21): the persisted answer values, not only the counts. Python twin:
// quirk/qramm/assessment_state.py row_coverage_status steps 3-4; both read the contract cases.
describe("dimensionStateFromAnswered — answer values (Phase 257 D-26)", () => {
  type AnswerMap = Record<string, Record<string, unknown>>
  const DIMS = ["CVI", "SGRM", "DPE", "ITR"] as const
  const qd = contract.question_dimensions as Record<string, string>

  function liveMaps(list: Array<{ question_number: number; answer_value: number }>): Record<string, Record<string, number>> {
    const out: Record<string, Record<string, number>> = { CVI: {}, SGRM: {}, DPE: {}, ITR: {} }
    for (const a of list) out[qd[String(a.question_number)]][String(a.question_number)] = a.answer_value
    return out
  }

  function apply(
    base: Array<{ question_number: number; answer_value: number }>,
    after: Array<{ question_number: number; answer_value: number }>,
  ) {
    const byQn = new Map(base.map((a) => [a.question_number, a.answer_value]))
    for (const a of after) byQn.set(a.question_number, a.answer_value)
    return [...byQn].map(([question_number, answer_value]) => ({ question_number, answer_value }))
  }

  function states(scored: AnswerMap | undefined, live: Record<string, Record<string, number>>) {
    return Object.fromEntries(
      DIMS.map((d) => {
        const n = Object.keys(live[d]).length
        return [d, dimensionStateFromAnswered(d, n, n, true, scored?.[d], live[d])]
      }),
    )
  }

  it("reads a changed value with an unchanged count as stale (contract changed_value_case)", () => {
    const c = contract.changed_value_case
    expect(liveMaps(c.answers_before_score)).toEqual(c.expected_answers_by_dimension)
    const live = liveMaps(apply(c.answers_before_score, c.answers_after_score))
    expect(states(c.expected_answers_by_dimension, live)).toEqual(c.expected_dimension_state)
  })

  it("falls back to the count rule when the score has no answer values (contract legacy_counts_only_case)", () => {
    const c = contract.legacy_counts_only_case
    const live = liveMaps(apply(c.answers, c.answers_after_score))
    expect(states(undefined, live)).toEqual(c.expected_dimension_state)
  })

  it("reads a non-integer persisted value as stale, never current (contract non_integer_answer_values_case)", () => {
    const c = contract.non_integer_answer_values_case
    const live = liveMaps(contract.answers)
    expect(states(c.answers_by_dimension as unknown as AnswerMap, live)).toEqual(c.expected_dimension_state)
  })

  it("reads a malformed extra persisted key as stale, and equal maps as current", () => {
    expect(dimensionStateFromAnswered("SGRM", 1, 1, true, { "31": 2, "99": "x" }, { "31": 2 })).toBe("stale")
    expect(dimensionStateFromAnswered("SGRM", 1, 1, true, { "31": 2 }, { "31": 2 })).toBe("self-assessed")
    expect(dimensionStateFromAnswered("CVI", 1, 1, true, { "1": 3 }, { "1": 3 })).toBe("scanner-measured")
    expect(dimensionStateFromAnswered("ITR", 0, 0, true, { "91": 4 }, {})).toBe("not-assessed")
  })
})

// Phase 279 plan 07 D-12: a dimension's state from ALL its rows, never the first. Rows of one
// dimension may now differ (an unanswered area reads pending beside answered ones).
describe("dimensionStateFromRows", () => {
  const row = (dimension: string, coverage_status: string) => ({
    dimension,
    coverage_status: coverage_status as "covered",
  })

  it("reads not-assessed when the dimension has no rows", () => {
    expect(dimensionStateFromRows([row("CVI", "covered")], "SGRM")).toBe("not-assessed")
    expect(dimensionStateFromRows([], "SGRM")).toBe("not-assessed")
  })

  it("skips a pending first area and takes the first assessed state", () => {
    const rows = [row("SGRM", "pending"), row("SGRM", "self-assessed"), row("SGRM", "self-assessed")]
    expect(dimensionStateFromRows(rows, "SGRM")).toBe("self-assessed")
    expect(dimensionStateFromRows([row("CVI", "pending"), row("CVI", "covered")], "CVI")).toBe("scanner-measured")
  })

  it("lets any stale row win over assessed and pending rows", () => {
    const rows = [row("ITR", "pending"), row("ITR", "self-assessed"), row("ITR", "stale")]
    expect(dimensionStateFromRows(rows, "ITR")).toBe("stale")
  })

  it("reads not-assessed when every row is pending or n/a", () => {
    expect(dimensionStateFromRows([row("ITR", "pending"), row("ITR", "n/a")], "ITR")).toBe("not-assessed")
  })

  it("ignores rows of other dimensions", () => {
    const rows = [row("CVI", "stale"), row("SGRM", "self-assessed")]
    expect(dimensionStateFromRows(rows, "SGRM")).toBe("self-assessed")
  })
})

describe("unansweredAreasSentence (Phase 279 D-22, D-25)", () => {
  it("returns null for no area", () => {
    expect(unansweredAreasSentence([])).toBeNull()
  })

  it("names one area with the same wording", () => {
    expect(unansweredAreasSentence(["2.2"])).toBe(
      "Unanswered practice areas count as 0 and set their dimension's score to 0: 2.2.",
    )
  })

  it("lists areas in numeric order, once each, joined by a comma and a space", () => {
    expect(unansweredAreasSentence(["2.3", "1.2", "2.2", "1.2"])).toBe(
      "Unanswered practice areas count as 0 and set their dimension's score to 0: 1.2, 2.2, 2.3.",
    )
    expect(unansweredAreasSentence(["1.10", "1.2"])).toContain(": 1.2, 1.10.")
  })
})

describe("unansweredAreasInAssessedDimensions", () => {
  const areas = [
    { dimension: "CVI", area: "1.1", answered: true },
    { dimension: "CVI", area: "1.2", answered: false },
    { dimension: "SGRM", area: "2.1", answered: false },
    { dimension: "DPE", area: "3.1", answered: false },
    { dimension: "ITR", area: "4.1", answered: false },
  ]

  it("lists unanswered areas of assessed dimensions only", () => {
    const states = {
      CVI: "scanner-measured",
      SGRM: "stale",
      DPE: "not-assessed",
      ITR: "self-assessed",
    } as const
    expect(unansweredAreasInAssessedDimensions(areas, states)).toEqual(["1.2", "4.1"])
  })

  it("is empty when no dimension is assessed", () => {
    const none = { CVI: "not-assessed", SGRM: "not-assessed", DPE: "not-assessed", ITR: "not-assessed" } as const
    expect(unansweredAreasInAssessedDimensions(areas, none)).toEqual([])
  })
})

describe("unansweredAreasFromRows", () => {
  const mk = (dimension: string, area: string, status: string, score: number | null = 0.5) =>
    ({
      practice_number: `${area}-NIST_PQC`, practice_area: area, dimension, framework: "NIST_PQC",
      static_weight: 1, relevance_score: score, scanner_informed: false, coverage_status: status,
    }) as Parameters<typeof unansweredAreasFromRows>[0][number]

  it("reads pending rows of an assessed, not stale dimension, once per area", () => {
    const rows = [
      mk("CVI", "1.1", "covered"), mk("CVI", "1.2", "pending", null), { ...mk("CVI", "1.2", "pending", null), framework: "NSM10" },
      mk("ITR", "4.1", "pending", null), mk("ITR", "4.2", "pending", null),
    ]
    expect(unansweredAreasFromRows(rows)).toEqual(["1.2"])
  })

  it("leaves out the pending areas of a stale dimension", () => {
    const rows = [mk("ITR", "4.1", "stale", null), mk("ITR", "4.2", "pending", null), mk("CVI", "1.1", "covered")]
    expect(unansweredAreasFromRows(rows)).toEqual([])
  })

  it("is empty when no row carries a score (unscored session)", () => {
    const rows = [mk("CVI", "1.1", "covered", null), mk("CVI", "1.2", "pending", null)]
    expect(unansweredAreasFromRows(rows)).toEqual([])
  })
})
