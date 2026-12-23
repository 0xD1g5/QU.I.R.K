/**
 * Phase 264 SENSOR-10 (D-07, UI-SPEC S1): a History row whose scoring failed
 * shows a neutral "Score unavailable" badge and "—" counts, never 0. It stays
 * comparable, and it does not raise the page's non-complete notice.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, screen, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let listReturn: { sessions: unknown[]; loading: boolean; error: string | null }
vi.mock("@/hooks/useScanList", () => ({ useScanList: () => listReturn }))
vi.mock("@/components/ScanCoverageChip", () => ({ ScanCoverageChip: () => null }))

const base = {
  total_endpoints: 5,
  profile: "standard",
  calibration: null,
  target: "10.0.0.1",
  finding_counts: { high: 0, medium: 0, low: 0 },
}
const NOTE = "Scores and finding counts are shown only for completed scans."
const CAL_NOTE = "Calibration not recorded for this scan; scored as balanced."
const TITLE = "This session could not be scored; see the server log."

async function renderPage(sessions: unknown[]) {
  listReturn = { sessions, loading: false, error: null }
  const { ScanHistoryPage } = await import("@/pages/scan-history")
  return render(
    <MemoryRouter>
      <ScanHistoryPage />
    </MemoryRouter>,
  )
}

afterEach(() => cleanup())

describe("ScanHistoryPage score error (264 D-07)", () => {
  it("shows Score unavailable with dash counts, an enabled compare box and no page notice", async () => {
    const view = await renderPage([
      {
        ...base, scan_id: "bad", scanned_at: "2026-12-02T09:00:00Z", score: null, rating: "",
        status: "complete", score_error: true,
        calibration_profile: "balanced", calibration_recorded: false, calibration_note: CAL_NOTE,
      },
    ])
    const badge = screen.getByLabelText("score: unavailable")
    expect(badge.textContent).toBe("Score unavailable")
    expect(badge.getAttribute("title")).toBe(TITLE)
    // The calibration note still renders beside the badge.
    expect(screen.getByText(CAL_NOTE)).toBeInTheDocument()
    const dashes = screen.getAllByLabelText("not counted")
    expect(dashes).toHaveLength(3)
    dashes.forEach((d) => expect(d.textContent).toBe("—"))
    // Counts never render as 0 for the failed row.
    const row = badge.closest("tr") as HTMLElement
    expect(within(row).queryByText("0")).toBeNull()
    const boxes = screen.getAllByRole("checkbox")
    expect(boxes).toHaveLength(1)
    expect((boxes[0] as HTMLButtonElement).disabled).toBe(false)
    expect(screen.queryByText(NOTE)).toBeNull()
    expect(view.container.textContent).not.toMatch(/Incomplete|Running/)
  })

  it("a running row with score_error still shows Running", async () => {
    await renderPage([
      {
        ...base, scan_id: "r", scanned_at: "2026-12-02T10:00:00Z", score: null, rating: "",
        status: "running", score_error: true,
      },
    ])
    expect(screen.getByLabelText("status: Running").textContent).toBe("Running")
    expect(screen.queryByLabelText("score: unavailable")).toBeNull()
  })

  it("a normal row is unchanged beside a failed one", async () => {
    const view = await renderPage([
      {
        ...base, scan_id: "ok", scanned_at: "2026-12-03T09:00:00Z", score: 61, rating: "FAIR",
        finding_counts: { high: 4, medium: 3, low: 2 }, status: "complete", score_error: false,
      },
      {
        ...base, scan_id: "bad", scanned_at: "2026-12-02T09:00:00Z", score: null, rating: "",
        status: "complete", score_error: true,
      },
    ])
    expect(screen.getAllByLabelText("score: unavailable")).toHaveLength(1)
    expect(screen.getAllByLabelText("not counted")).toHaveLength(3)
    expect(view.container.textContent).toContain("61")
    expect(screen.getByText("4")).toBeInTheDocument()
    expect(screen.getAllByRole("checkbox").every((b) => !(b as HTMLButtonElement).disabled)).toBe(true)
  })
})
