import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { setupServer } from "msw/node"
import { http, HttpResponse } from "msw"
import { MemoryRouter } from "react-router-dom"
import { AssessmentPage } from "@/pages/qramm-assessment"
import { QRAMMContext } from "@/context/QRAMMContext"
import { DIMENSIONS, DIMENSION_PRACTICE_AREAS } from "@/lib/qramm-constants"
import type { QuestionItem } from "@/types/api"

// Phase 269 QRAMM-21 (D-15, U-07): a failed GET /api/qramm/questions is shown
// above the tabs with a Reload Questions retry, and the Scorecard never invents
// "Not assessed" from an empty catalog.

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

vi.mock("@/hooks/useQRAMMSession", () => ({
  useQRAMMSession: () => ({
    session: {
      session_id: 1,
      org_name: null,
      created_at: null,
      status: "in_progress",
      answers_count: 0,
    },
    loading: false,
    error: null,
    reload: () => {},
    resetSession: () => {},
  }),
}))

const S15 = "The question catalog could not be loaded. Select Reload Questions to try again."
const S16 = "The question catalog could not be loaded, so per-dimension progress is unavailable."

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

const server = setupServer(
  http.get("/api/qramm/questions", () => new HttpResponse(null, { status: 500 })),
)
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

function renderPage(withScore = false) {
  const ctx = {
    sessionId: 1,
    setSessionId: () => {},
    answers: new Map(),
    setAnswer: () => {},
    resetAnswers: () => {},
    profile: null,
    setProfile: () => {},
    scoreResult: withScore ? SCORE : null,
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

describe("AssessmentPage — QRAMM-21 catalog load failure", () => {
  it("shows the S-15 strip with Reload Questions, S-16 on the Scorecard and no Not assessed badge", async () => {
    renderPage(true)
    const strip = await screen.findByRole("alert")
    expect(strip.textContent).toBe(S15)
    expect(screen.getByRole("button", { name: "Reload Questions" })).toBeTruthy()
    expect(screen.getByRole("tab", { name: "Compliance Map" })).toBeTruthy()

    fireEvent.mouseDown(screen.getByRole("tab", { name: "Scorecard" }), { button: 0 })
    fireEvent.click(screen.getByRole("tab", { name: "Scorecard" }))
    expect(await screen.findByText(S16)).toBeTruthy()
    expect(screen.queryAllByText("Not assessed")).toHaveLength(0)
  })

  it("reloads successfully: the strip unmounts and focus moves to the active tab", async () => {
    renderPage()
    const btn = await screen.findByRole("button", { name: "Reload Questions" })
    server.use(http.get("/api/qramm/questions", () => HttpResponse.json(CATALOG)))
    fireEvent.click(btn)
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("tab", { name: "CVI" })))
  })

  it("a failed reload re-renders the strip and focuses the Reload Questions button", async () => {
    renderPage()
    const btn = await screen.findByRole("button", { name: "Reload Questions" })
    fireEvent.click(btn)
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toBe(S15)
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Reload Questions" }))
    })
  })

  it("269 review IN-07: a failed reload re-announces the alert as a new node", async () => {
    renderPage()
    const first = await screen.findByRole("alert")
    let release: () => void = () => {}
    server.use(
      http.get("/api/qramm/questions", async () => {
        await new Promise<void>((resolve) => {
          release = resolve
        })
        return new HttpResponse(null, { status: 500 })
      }),
    )
    fireEvent.click(screen.getByRole("button", { name: "Reload Questions" }))
    await screen.findByRole("button", { name: /Reloading/ })
    // Still the same node while the reload is in flight: nothing new to announce yet.
    expect(screen.getByRole("alert")).toBe(first)
    release()
    await waitFor(() => expect(screen.getByRole("button", { name: "Reload Questions" })).toBeTruthy())
    const second = screen.getByRole("alert")
    expect(second).not.toBe(first)
    expect(second.textContent).toBe(S15)
  })

  it("disables the button and reads Reloading… while the reload is in flight", async () => {
    renderPage()
    const btn = await screen.findByRole("button", { name: "Reload Questions" })
    let release: () => void = () => {}
    server.use(
      http.get("/api/qramm/questions", async () => {
        await new Promise<void>((resolve) => {
          release = resolve
        })
        return HttpResponse.json(CATALOG)
      }),
    )
    fireEvent.click(btn)
    const busy = await screen.findByRole("button", { name: /Reloading/ })
    expect((busy as HTMLButtonElement).disabled).toBe(true)
    expect(busy.textContent).toContain("Reloading…")
    release()
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull())
  })
})
