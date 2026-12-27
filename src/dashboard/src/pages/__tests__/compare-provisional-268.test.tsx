/**
 * Phase 268 D-08/D-09: an Incomplete or Running side is never presented as final.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let compareReturn: { data: unknown; loading: boolean; error: string | null }
vi.mock("@/hooks/useCompareData", () => ({ useCompareData: () => compareReturn }))

const SUBS = {
  hygiene: 50, modern_tls: 65, identity_trust: 55,
  agility_signals: 45, data_at_rest: 60, data_in_motion: 65,
}

const summary = (id: string, score: number, status?: string) => ({
  scan_id: id,
  scanned_at: "2026-09-13T23:22:00Z",
  score,
  subscores: SUBS,
  rating: "FAIR",
  ...(status ? { status } : {}),
})

const finding = { host: "h1", protocol: "HTTP", severity: "HIGH", title: "Unencrypted HTTP service", port: 80 }

function makeData(statusA: string | undefined, statusB: string | undefined, added: unknown[] = [finding]) {
  return {
    scan_a: summary("a", 41, statusA),
    scan_b: summary("b", 77, statusB),
    score_delta: 36,
    subscore_deltas: {
      hygiene: 5, modern_tls: 5, identity_trust: 5,
      agility_signals: 5, data_at_rest: 5, data_in_motion: 5,
    },
    added_findings: added,
    removed_findings: [],
    changed_endpoints: [],
    endpoints_only_in_a: [],
    endpoints_only_in_b: [],
    hardware_drift: [],
  }
}

async function renderCompare(data: unknown) {
  compareReturn = { data, loading: false, error: null }
  const { ComparePage } = await import("@/pages/compare")
  return render(
    <MemoryRouter initialEntries={["/compare?a=a&b=b"]}>
      <ComparePage />
    </MemoryRouter>,
  )
}

afterEach(() => cleanup())

describe("ComparePage provisional comparison (268 D-09)", () => {
  it("marks an incomplete scan B as provisional and withholds its numbers", async () => {
    const view = await renderCompare(makeData("complete", "incomplete"))
    const banner = view.container.querySelector<HTMLElement>("[data-compare-provisional]")
    expect(banner).not.toBeNull()
    expect(banner?.getAttribute("role")).toBe("status")
    expect(within(banner as HTMLElement).getByText("Comparison is provisional")).toBeTruthy()
    expect(
      within(banner as HTMLElement).getByText(
        "Scan B is incomplete: it did not finish, so its score, subscores and counts are withheld. The finding and endpoint lists below are provisional: they show only what was recorded before it stopped.",
      ),
    ).toBeTruthy()
    expect(view.getByLabelText("status: Incomplete")).toBeTruthy()
    expect(view.queryByText("77")).toBeNull()
    expect(view.getByText("41")).toBeTruthy()
    expect(view.getByText("Score not comparable")).toBeTruthy()

    for (const t of view.getAllByRole("tab")) {
      expect(t.textContent ?? "").not.toMatch(/\d/)
    }
    // Findings tab content is active by default: Added and Removed headings.
    expect(view.getByText("Added").textContent).toBe("Added (provisional)")
    expect(view.getByText("Removed").textContent).toBe("Removed (provisional)")
    // Added row still renders.
    expect(view.getByText("Unencrypted HTTP service")).toBeTruthy()
  })

  it("withholds B's subscore cells and every delta, and keeps A's values", async () => {
    const view = await renderCompare(makeData("complete", "incomplete"))
    const { fireEvent } = await import("@testing-library/react")
    const tab = view.getByRole("tab", { name: "Subscores" })
    fireEvent.mouseDown(tab, { button: 0, ctrlKey: false })
    const rows = Array.from(view.container.querySelectorAll("tbody tr"))
    const subRows = rows.filter((r) => r.textContent?.includes("Hygiene"))
    expect(subRows.length).toBe(1)
    const cells = Array.from(subRows[0].querySelectorAll("td"))
    expect(cells[1].textContent).toBe("50")
    expect(cells[2].querySelector('[aria-label="withheld"]')).not.toBeNull()
    expect(cells[3].querySelector('[aria-label="withheld"]')).not.toBeNull()
    // Six pillars x (B + delta) = 12 withheld cells, none for A.
    expect(view.container.querySelectorAll('[aria-label="withheld"]').length).toBe(12)
  })

  it("uses the running wording for a scan that is still running", async () => {
    const view = await renderCompare(makeData("running", "complete"))
    expect(view.getByLabelText("status: Running")).toBeTruthy()
    expect(
      view.getByText(
        "Scan A is still running, so its score, subscores and counts are withheld. The finding and endpoint lists below are provisional: they show only what has been recorded so far.",
      ),
    ).toBeTruthy()
  })

  it("shows qualified empty-list copy instead of a final no-change claim", async () => {
    const view = await renderCompare(makeData("complete", "incomplete", []))
    expect(
      view.getByText("No added findings in what these scans recorded before it stopped."),
    ).toBeTruthy()
    expect(view.queryByText("No new findings since the earlier scan.")).toBeNull()
  })

  it("renders a complete comparison exactly as before", async () => {
    for (const [a, b] of [["complete", "complete"], [undefined, undefined]] as const) {
      const view = await renderCompare(makeData(a, b))
      expect(view.container.querySelector("[data-compare-provisional]")).toBeNull()
      expect(view.getByText("77")).toBeTruthy()
      expect(view.getByRole("tab", { name: "Findings (1)" })).toBeTruthy()
      expect(view.getByRole("tab", { name: "Subscores (6)" })).toBeTruthy()
      expect(view.getByText("Added (1)")).toBeTruthy()
      expect(view.getByText("+36 pts improvement")).toBeTruthy()
      cleanup()
    }
    const view = await renderCompare(makeData("complete", "complete", []))
    expect(view.getByText("No new findings since the earlier scan.")).toBeTruthy()
  })
})
