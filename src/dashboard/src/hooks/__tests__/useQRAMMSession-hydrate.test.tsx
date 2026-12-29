// Phase 269 D-19 (QRAMM-22): useQRAMMSession seeds the session's saved score into the QRAMM
// context so the Scorecard's legacy "Recalculate" branch is reachable, without ever overwriting
// a score calculated during this visit. Real hook, real QRAMMProvider, real fetchApi; only the
// global fetch is stubbed.
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, renderHook, screen, waitFor, act } from "@testing-library/react"
import type { ReactNode } from "react"
import { useContext } from "react"
import { QRAMMProvider } from "@/context/QRAMMProvider"
import { QRAMMContext } from "@/context/QRAMMContext"
import type { ScoreResult } from "@/context/QRAMMContext"
import { useQRAMMSession } from "@/hooks/useQRAMMSession"
import { ScorecardTab } from "@/components/qramm/ScorecardTab"
import { buildCatalog } from "@/components/qramm/__tests__/scorecard-fixtures"

const SUMMARY = {
  session_id: 7,
  org_name: "Acme",
  created_at: "2026-10-24T00:00:00",
  status: "scored",
  answers_count: 0,
}

// No answered_by_dimension: a score saved before Phase 234 (legacy).
const LEGACY_SCORE: ScoreResult = {
  overall: 55,
  maturity: "Developing",
  dimensions: {
    CVI: { score: 2, weighted: 0.5 },
    SGRM: { score: 2, weighted: 0.5 },
    DPE: { score: 2, weighted: 0.5 },
    ITR: { score: 2, weighted: 0.5 },
  },
  profile_multiplier: 1.0,
}

const FRESH_SCORE: ScoreResult = { ...LEGACY_SCORE, overall: 80, maturity: "Advanced" }

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  })
}

const fetchSpy = vi.fn()

interface Routes {
  detail?: () => Response | Promise<Response>
}

function install(routes: Routes = {}) {
  fetchSpy.mockImplementation(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url === "/api/qramm/sessions") return json([SUMMARY])
    if (url === "/api/qramm/sessions/7/answers") return json([])
    if (url === "/api/qramm/sessions/7") {
      return routes.detail ? routes.detail() : json({ ...SUMMARY, score: LEGACY_SCORE })
    }
    return new Response("<!doctype html>", { status: 200, headers: { "content-type": "text/html" } })
  })
}

function detailCount(): number {
  return fetchSpy.mock.calls.filter((c) => String(c[0]) === "/api/qramm/sessions/7").length
}

function wrapper({ children }: { children: ReactNode }) {
  return <QRAMMProvider>{children}</QRAMMProvider>
}

function useBoth() {
  return { ctx: useContext(QRAMMContext), session: useQRAMMSession() }
}

beforeEach(() => {
  fetchSpy.mockReset()
  vi.stubGlobal("fetch", fetchSpy)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("useQRAMMSession saved-score hydration (D-19)", () => {
  it("hydrates a legacy saved score and the Scorecard shows the Recalculate label", async () => {
    install()
    function Harness() {
      useQRAMMSession()
      return <ScorecardTab qnToDim={buildCatalog()} qnToArea={new Map()} />
    }
    render(<Harness />, { wrapper })
    await waitFor(() =>
      expect(screen.getAllByText("Recalculate to apply the updated overall").length).toBeGreaterThan(0),
    )
  })

  it("a score calculated during the visit is not overwritten", async () => {
    let release: (r: Response) => void = () => {}
    install({ detail: () => new Promise<Response>((res) => { release = res }) })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    act(() => result.current.ctx.setScoreResult(FRESH_SCORE))
    await act(async () => {
      release(json({ ...SUMMARY, score: LEGACY_SCORE }))
    })
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    expect(result.current.ctx.scoreResult).toEqual(FRESH_SCORE)
  })

  it("hydrates once per session id and again after resetSession", async () => {
    install()
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(result.current.ctx.scoreResult).toEqual(LEGACY_SCORE))
    expect(detailCount()).toBe(1)
    act(() => result.current.session.reload())
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    await waitFor(() =>
      expect(fetchSpy.mock.calls.filter((c) => String(c[0]) === "/api/qramm/sessions").length).toBe(2),
    )
    expect(detailCount()).toBe(1)
    act(() => result.current.session.resetSession())
    act(() => result.current.session.reload())
    await waitFor(() => expect(detailCount()).toBe(2))
  })

  it.each([
    ["a 500", () => new Response("boom", { status: 500 })],
    ["a non-JSON 200", () => new Response("<!doctype html>", { status: 200, headers: { "content-type": "text/html" } })],
  ])("%s detail response changes nothing and sets no error", async (_name, detail) => {
    install({ detail })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    expect(result.current.ctx.scoreResult).toBeNull()
    expect(result.current.session.error).toBeNull()
  })

  it("269 review WR-02: a slow detail fetch does not hold the page spinner", async () => {
    install({ detail: () => new Promise<Response>(() => {}) })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    expect(result.current.ctx.scoreResult).toBeNull()
  })

  it("269 review WR-02: a reload during the detail fetch does not lose hydration", async () => {
    let release: (r: Response) => void = () => {}
    let calls = 0
    install({
      detail: () => {
        calls += 1
        if (calls === 1) return new Promise<Response>((res) => { release = res })
        return json({ ...SUMMARY, score: LEGACY_SCORE })
      },
    })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    act(() => result.current.session.reload())
    await act(async () => {
      release(json({ ...SUMMARY, score: LEGACY_SCORE }))
    })
    await waitFor(() => expect(result.current.ctx.scoreResult).toEqual(LEGACY_SCORE))
    expect(detailCount()).toBe(2)
  })

  it.each([
    ["no dimensions", { overall: 55, maturity: "Developing", profile_multiplier: 1 }],
    ["dimensions as a list", { ...LEGACY_SCORE, dimensions: [1, 2] }],
    ["a non-object score", "55"],
    ["a dimension without a numeric score", { ...LEGACY_SCORE, dimensions: { CVI: { score: "2" } } }],
  ])("269 review IN-08: a saved score with %s is not hydrated", async (_name, score) => {
    install({ detail: () => json({ ...SUMMARY, score }) })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    await act(async () => {})
    expect(result.current.ctx.scoreResult).toBeNull()
    expect(result.current.session.error).toBeNull()
  })

  it("a session with no score hydrates nothing", async () => {
    install({ detail: () => json({ ...SUMMARY }) })
    const { result } = renderHook(useBoth, { wrapper })
    await waitFor(() => expect(detailCount()).toBe(1))
    await waitFor(() => expect(result.current.session.loading).toBe(false))
    expect(result.current.ctx.scoreResult).toBeNull()
  })
})
