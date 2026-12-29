import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, fireEvent } from "@testing-library/react"
import { setupServer } from "msw/node"
import { http, HttpResponse } from "msw"
import { MemoryRouter } from "react-router-dom"
import { AssessmentPage } from "@/pages/qramm-assessment"
import { QRAMMContext } from "@/context/QRAMMContext"
import { DIMENSIONS, DIMENSION_PRACTICE_AREAS } from "@/lib/qramm-constants"
import type { QuestionItem } from "@/types/api"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

vi.mock("@/hooks/useQRAMMSession", () => ({
  useQRAMMSession: () => ({
    session: { session_id: 1, org_name: null, created_at: null, status: "in_progress", answers_count: 0 },
    loading: false,
    error: null,
    reload: () => {},
    resetSession: () => {},
  }),
}))

function buildCatalog(): QuestionItem[] {
  const questions: QuestionItem[] = []
  let n = 1
  for (const dim of DIMENSIONS) {
    for (const pa of DIMENSION_PRACTICE_AREAS[dim]) {
      for (let i = 0; i < 2; i++) {
        questions.push({
          question_number: n,
          dimension: dim,
          practice_area: pa,
          text: `Question ${n}`,
          maturity_labels: ["1", "2", "3", "4"],
        })
        n++
      }
    }
  }
  return questions
}

const CATALOG = buildCatalog()

// Review IN-04 (Phase 279 D-22): the Scorecard's unanswered-areas sentence is fed by the page, so it
// is asserted once through AssessmentPage with a loaded catalog. Without the page passing the
// question-to-area map the sentence disappears and every unit test of the tab stays green.

const server = setupServer(http.get("/api/qramm/questions", () => HttpResponse.json(CATALOG)))
beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const SCORE = {
  overall: 2,
  maturity: "Developing",
  dimensions: {
    CVI: { score: 2, weighted: 0.5 },
    SGRM: { score: 2, weighted: 0.5 },
    DPE: { score: 2, weighted: 0.5 },
    ITR: { score: 2, weighted: 0.5 },
  },
  profile_multiplier: 1.0,
  answered_by_dimension: { CVI: 1, SGRM: 1, DPE: 1, ITR: 1 },
}

function renderPage() {
  const ctx = {
    sessionId: 1,
    setSessionId: () => {},
    // One answered question per dimension, so each is assessed and none is stale: the rest of its areas are unanswered.
    answers: new Map(
      DIMENSIONS.map((d) => [CATALOG.find((q) => q.dimension === d)!.question_number, { answer_value: 2 }]),
    ),
    setAnswer: () => {},
    resetAnswers: () => {},
    profile: null,
    setProfile: () => {},
    scoreResult: SCORE,
    setScoreResult: () => {},
    confirmAnswer: () => {},
    clearPendingDebounces: () => {},
  }
  return render(
    <QRAMMContext.Provider value={ctx as never}>
      <MemoryRouter>
        <AssessmentPage />
      </MemoryRouter>
    </QRAMMContext.Provider>,
  )
}

describe("AssessmentPage: the Scorecard names the unanswered practice areas (D-22)", () => {
  it("shows the unanswered-areas sentence once, with the areas of the catalog", async () => {
    renderPage()
    fireEvent.mouseDown(await screen.findByRole("tab", { name: "Scorecard" }), { button: 0 })
    fireEvent.click(screen.getByRole("tab", { name: "Scorecard" }))
    const el = await screen.findByTestId("qramm-unanswered-areas")
    expect(screen.getAllByTestId("qramm-unanswered-areas")).toHaveLength(1)
    expect(el.textContent).toMatch(/^Unanswered practice areas count as 0 and set their dimension's score to 0: [0-9]\.[0-9]/)
    // the first question of each dimension sits in its first practice area, so that area is answered
    const firstAreas = DIMENSIONS.map((d) => DIMENSION_PRACTICE_AREAS[d][0])
    for (const area of firstAreas) expect(el.textContent).not.toContain(area)
    expect(el.textContent).toContain(DIMENSION_PRACTICE_AREAS[DIMENSIONS[0]][1])
  })
})
