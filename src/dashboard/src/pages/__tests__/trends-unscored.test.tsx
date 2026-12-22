/**
 * Phase 264 SENSOR-10 (D-08, UI-SPEC S2): the Trends timeline says how many
 * sessions it could not score and so did not plot; it says nothing when none.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, screen } from "@testing-library/react"

let timelineReturn: { data: unknown; loading: boolean; error: string | null }
vi.mock("@/hooks/useTimelineData", () => ({ useTimelineData: () => timelineReturn }))
vi.mock("@/hooks/useTrendsData", () => ({
  useTrendsData: () => ({
    data: {
      current_session_ts: "2026-12-02T10:00:00Z", previous_session_ts: "2026-12-01T10:00:00Z",
      current_score: 70, previous_score: 61, score_delta: 9,
      new_high: 0, new_medium: 0, new_low: 0, resolved_high: 0, resolved_medium: 0, resolved_low: 0,
      scan_errors_new_count: 0, scan_errors_resolved_count: 0,
      new_findings_sample: [], resolved_findings_sample: [], severity_transitions: [],
      new_total: 0, resolved_total: 0,
    },
    loading: false,
    error: null,
  }),
}))

const LINE = "2 session(s) could not be scored and are not plotted."

async function renderTrends(timeline: Record<string, unknown>) {
  timelineReturn = { data: timeline, loading: false, error: null }
  const { TrendsPage } = await import("@/pages/trends")
  return render(<TrendsPage />)
}

afterEach(() => cleanup())

describe("TrendsPage unscored sessions (264 D-08)", () => {
  it("shows the unscored line as the last child of the timeline section", async () => {
    const view = await renderTrends({ sessions: [], unscored_sessions: 2 })
    const line = screen.getByText(LINE)
    expect(line.hasAttribute("data-unscored-sessions")).toBe(true)
    const section = line.closest("section") as HTMLElement
    expect(section.querySelector("h2")?.textContent).toBe("Score & Pillar Timeline")
    expect(section.lastElementChild).toBe(line)
    expect(view.container.querySelectorAll("[data-unscored-sessions]")).toHaveLength(1)
  })

  it("shows nothing when unscored_sessions is 0", async () => {
    const view = await renderTrends({ sessions: [], unscored_sessions: 0 })
    expect(view.container.querySelector("[data-unscored-sessions]")).toBeNull()
    expect(view.container.textContent).not.toMatch(/could not be scored/)
  })

  it("shows nothing when unscored_sessions is absent", async () => {
    const view = await renderTrends({ sessions: [] })
    expect(view.container.querySelector("[data-unscored-sessions]")).toBeNull()
  })
})
