import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let compareReturn: { data: unknown; loading: boolean; error: string | null }
vi.mock("@/hooks/useCompareData", () => ({ useCompareData: () => compareReturn }))

const summary = (id: string) => ({
  scan_id: id,
  scanned_at: "2026-09-13T23:22:00Z",
  score: 50,
  subscores: {},
  rating: "FAIR",
})

afterEach(() => cleanup())

describe("ComparePage fleet drift heading (262 D-08)", () => {
  it("Compare drift block is headed as a fleet-wide change list", async () => {
    compareReturn = {
      data: {
        scan_a: summary("a"),
        scan_b: summary("b"),
        score_delta: 0,
        subscore_deltas: {},
        added_findings: [],
        removed_findings: [],
        changed_endpoints: [],
        endpoints_only_in_a: [],
        endpoints_only_in_b: [],
        hardware_drift: [],
      },
      loading: false,
      error: null,
    }
    const { ComparePage } = await import("@/pages/compare")
    const view = render(
      <MemoryRouter initialEntries={["/compare?a=a&b=b"]}>
        <ComparePage />
      </MemoryRouter>,
    )
    const headings = Array.from(view.container.querySelectorAll("h2")).map((h) => h.textContent)
    expect(headings).toContain("Fleet-wide hardware changes between these two scans' dates")
    expect(headings).not.toContain("Recent Lifecycle Changes")
  })
})
