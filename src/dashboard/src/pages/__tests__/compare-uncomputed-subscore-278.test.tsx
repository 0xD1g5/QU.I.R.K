/**
 * Phase 278 review fix: a subscore that was not computed (null) shows a dash in the Compare
 * table, like the headline score above it, never an empty cell.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, fireEvent } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let compareReturn: { data: unknown; loading: boolean; error: string | null }
vi.mock("@/hooks/useCompareData", () => ({ useCompareData: () => compareReturn }))

const summary = (id: string, subs: Record<string, number | null>) => ({
  scan_id: id,
  scanned_at: "2026-09-13T23:22:00Z",
  score: 60,
  subscores: subs,
  rating: "FAIR",
  status: "complete",
})

const FULL = { hygiene: 50, modern_tls: 65, identity_trust: 55, agility_signals: 45, data_at_rest: 60, data_in_motion: 65 }

afterEach(() => cleanup())

describe("Compare subscore cells for a pillar that was not computed", () => {
  it("shows a dash in both scan columns", async () => {
    compareReturn = {
      data: {
        scan_a: summary("a", { ...FULL, agility_signals: null }),
        scan_b: summary("b", { ...FULL, data_at_rest: null }),
        score_delta: 0,
        subscore_deltas: { hygiene: 0, modern_tls: 0, identity_trust: 0, agility_signals: null, data_at_rest: null, data_in_motion: 0 },
        added_findings: [], removed_findings: [], changed_endpoints: [],
        endpoints_only_in_a: [], endpoints_only_in_b: [], hardware_drift: [],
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
    fireEvent.mouseDown(view.getByRole("tab", { name: /Subscores/ }), { button: 0, ctrlKey: false })
    const rows = Array.from(view.container.querySelectorAll("tbody tr"))
    const cells = (label: string) =>
      Array.from(rows.find((r) => r.textContent?.includes(label))!.querySelectorAll("td")).map((c) => c.textContent)
    expect(cells("Agility").slice(1, 3)).toEqual(["—", "45"])
    expect(cells("Data at Rest").slice(1, 3)).toEqual(["60", "—"])
  })
})
