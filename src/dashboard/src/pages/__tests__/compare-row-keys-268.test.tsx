/**
 * Phase 268 IN-03: the duplicate-occurrence suffix cannot collide with a real instance
 * that happens to read "#1".
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let compareReturn: { data: unknown; loading: boolean; error: string | null }
vi.mock("@/hooks/useCompareData", () => ({ useCompareData: () => compareReturn }))

const summary = (id: string) => ({
  scan_id: id, scanned_at: "2026-09-13T23:22:00Z", score: 50, subscores: {}, rating: "FAIR",
})

afterEach(() => cleanup())

describe("ComparePage row keys (IN-03)", () => {
  it("raises no duplicate-key warning when an instance literally reads #1", async () => {
    const base = { host: "h1", protocol: "HTTPS", severity: "HIGH", title: "T", port: 443 }
    compareReturn = {
      data: {
        scan_a: summary("a"), scan_b: summary("b"), score_delta: 0, subscore_deltas: {},
        added_findings: [
          { ...base, instance: "" },
          { ...base, instance: "" },
          { ...base, instance: "#1" },
        ],
        removed_findings: [], changed_endpoints: [], endpoints_only_in_a: [],
        endpoints_only_in_b: [], hardware_drift: [],
      },
      loading: false,
      error: null,
    }
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {})
    const { ComparePage } = await import("@/pages/compare")
    const view = render(
      <MemoryRouter initialEntries={["/compare?a=a&b=b"]}>
        <ComparePage />
      </MemoryRouter>,
    )
    expect(view.container.querySelectorAll("tbody tr").length).toBe(3)
    const dup = errSpy.mock.calls.filter((c) => String(c[0]).includes("same key"))
    errSpy.mockRestore()
    expect(dup).toEqual([])
  })
})
