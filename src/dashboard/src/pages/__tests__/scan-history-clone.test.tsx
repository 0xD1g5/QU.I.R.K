/**
 * Phase 250 Plan 13 (PARITY-12; D-09, D-10): Scan History's Clone navigates to
 * /scan/new?clone=<job_id> when the session has a job id and a profile.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, screen, fireEvent } from "@testing-library/react"
import { useEffect } from "react"
import { MemoryRouter, useLocation } from "react-router-dom"

let listReturn: { sessions: unknown[]; loading: boolean; error: string | null }
vi.mock("@/hooks/useScanList", () => ({ useScanList: () => listReturn }))
vi.mock("@/components/ScanCoverageChip", () => ({ ScanCoverageChip: () => null }))

const base = {
  scanned_at: "2026-12-01T10:00:00Z", total_endpoints: 5, score: 61, calibration: "strict",
  target: "10.0.0.1", rating: "FAIR", status: "complete",
  finding_counts: { high: 1, medium: 1, low: 1 },
}

const seen = { url: "" }
function Probe() {
  const loc = useLocation()
  useEffect(() => { seen.url = loc.pathname + loc.search })
  return null
}

async function renderPage(sessions: unknown[]) {
  listReturn = { sessions, loading: false, error: null }
  const { ScanHistoryPage } = await import("@/pages/scan-history")
  render(
    <MemoryRouter initialEntries={["/history"]}>
      <ScanHistoryPage />
      <Probe />
    </MemoryRouter>,
  )
}

afterEach(() => cleanup())

describe("ScanHistoryPage Clone (PARITY-12)", () => {
  it("uses the job id when the session has one", async () => {
    await renderPage([{ ...base, scan_id: "s1", profile: "deep", job_id: "job-42" }])
    fireEvent.click(screen.getByRole("button", { name: "Clone" }))
    expect(seen.url).toContain("/scan/new?")
    expect(seen.url).toContain("clone=job-42")
    expect(seen.url).toContain("target=10.0.0.1")
    expect(seen.url).toContain("profile=deep")
    expect(seen.url).toContain("calibration=strict")
  })

  it("keeps today's URL for a reconstructed session", async () => {
    await renderPage([{ ...base, scan_id: "s2", profile: null, job_id: "job-9" }])
    fireEvent.click(screen.getByRole("button", { name: "Clone" }))
    expect(seen.url).toContain("reconstructed=1")
    expect(seen.url).not.toContain("clone=")
  })
})
