/**
 * Phase 258 CAL-01 / CAL-02 / D-03: every score surface shows the scan's own
 * calibration. When the API says the calibration was not recorded it sends
 * `calibration_note` ("Calibration not recorded for this scan; scored as
 * <profile>."), and the page renders that string verbatim. When the
 * calibration was recorded the note is null and the page names the profile.
 * No page computes or hard-codes the note text, so the note in these fixtures
 * is deliberately NOT the production sentence: a page that rebuilt the text
 * from `calibration_profile` would fail these assertions.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

const NOTE = "API NOTE 258: calibration not recorded; scored as lenient."
const NOTE_B = "API NOTE 258 (B side): scored as strict."

const SUBSCORES = {
  hygiene: 20, modern_tls: 18, identity_trust: 15,
  agility_signals: 12, data_at_rest: 10, data_in_motion: 9,
}

function scanFixture(cal: Record<string, unknown>) {
  return {
    meta: { scan_id: "scan-1", scanned_at: "2026-12-01T00:00:00Z", total_endpoints: 4, total_findings: 0 },
    score: { score: 72, rating: "GOOD", subscores: SUBSCORES, drivers: [], ...cal },
    confidence: { confidence_score: 0.8, confidence_rating: "HIGH", factor_breakdown: {} },
    findings: [],
    certificates: [],
    cbom_components: [],
    roadmap: { nodes: [], edges: [] },
    identity_findings: [],
    motion_findings: [],
    dar_findings: [],
    hardware_findings: [],
    hardware_devices: [],
    partial_failures: [],
    excluded_cert_count: 0,
    projected_score: null,
  }
}

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null, loading: true, error: null,
}
let listReturn: { sessions: unknown[]; loading: boolean; error: string | null } = {
  sessions: [], loading: true, error: null,
}
let trendsReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null, loading: true, error: null,
}
let compareReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null, loading: true, error: null,
}

vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))
vi.mock("@/hooks/useScanList", () => ({ useScanList: () => listReturn }))
vi.mock("@/hooks/useTrendsData", () => ({ useTrendsData: () => trendsReturn }))
vi.mock("@/hooks/useTimelineData", () => ({
  useTimelineData: () => ({ data: { sessions: [] }, loading: false, error: null }),
}))
vi.mock("@/hooks/useCompareData", () => ({ useCompareData: () => compareReturn }))
vi.mock("@/hooks/useQRAMMPrintData", () => ({
  useQRAMMPrintData: () => ({ scoreResult: null, complianceRows: null, loading: false, error: null }),
}))
vi.mock("@/hooks/useMergeLatest", () => ({
  useMergeLatest: () => ({ merge: null, loading: false, error: null }),
}))
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ id: "general", label: "General", Icon: () => null, accentColor: "", navItem: null }),
}))
vi.mock("@/components/RegressionAlertChip", () => ({ RegressionAlertChip: () => null }))
vi.mock("@/components/ScanCoverageChip", () => ({ ScanCoverageChip: () => null }))
const fetchApiMock = vi.fn().mockImplementation(() =>
  Promise.resolve({ ok: false, status: 404, json: async () => ({}) }),
)
vi.mock("@/lib/api", () => ({ fetchApi: (...args: unknown[]) => fetchApiMock(...args) }))

afterEach(() => {
  cleanup()
  document.body.removeAttribute("data-ready")
})

async function renderExecutive(cal: Record<string, unknown>) {
  scanDataReturn = { data: scanFixture(cal), loading: false, error: null }
  const { ExecutivePage } = await import("@/pages/executive")
  const view = render(
    <MemoryRouter>
      <ExecutivePage />
    </MemoryRouter>,
  )
  await waitFor(() => expect(fetchApiMock).toHaveBeenCalledWith("/api/reports/latest/manifest"))
  return view
}

describe("Calibration note on score surfaces (258 D-03)", () => {
  it("headline shows the calibration note when the scan's calibration was not recorded", async () => {
    await renderExecutive({
      calibration_profile: "lenient", calibration_recorded: false, calibration_note: NOTE,
    })
    expect(screen.getByText(NOTE)).toBeInTheDocument()
    // The recorded-profile label never sits beside a not-recorded note.
    expect(screen.queryByText("Calibration: lenient")).not.toBeInTheDocument()
  })

  it("headline shows no note and names the profile when the calibration was recorded", async () => {
    const view = await renderExecutive({
      calibration_profile: "strict", calibration_recorded: true, calibration_note: null,
    })
    expect(screen.getByText("Calibration: strict")).toBeInTheDocument()
    expect(view.container.querySelector("[data-calibration-note]")).toBeNull()
    expect(view.container.textContent).not.toMatch(/not recorded/i)
  })

  it("history row, trends panel, compare sides and print view show the API note verbatim", async () => {
    // Scan History: one row not recorded, one recorded.
    listReturn = {
      sessions: [
        {
          scan_id: "h1", scanned_at: "2026-12-01T10:00:00Z", total_endpoints: 5, score: 61,
          profile: "standard", calibration: null, target: "10.0.0.1", rating: "FAIR",
          finding_counts: { high: 1, medium: 0, low: 0 }, status: "complete",
          calibration_profile: "lenient", calibration_recorded: false, calibration_note: NOTE,
        },
        {
          scan_id: "h2", scanned_at: "2026-12-02T10:00:00Z", total_endpoints: 5, score: 70,
          profile: "standard", calibration: "strict", target: "10.0.0.2", rating: "GOOD",
          finding_counts: { high: 0, medium: 0, low: 0 }, status: "complete",
          calibration_profile: "strict", calibration_recorded: true, calibration_note: null,
        },
      ],
      loading: false,
      error: null,
    }
    const { ScanHistoryPage } = await import("@/pages/scan-history")
    render(
      <MemoryRouter>
        <ScanHistoryPage />
      </MemoryRouter>,
    )
    expect(screen.getAllByText(NOTE)).toHaveLength(1)
    expect(screen.getByText("Calibration: strict")).toBeInTheDocument()
    cleanup()

    // Trends: the current session's note on the Score Delta panel.
    trendsReturn = {
      data: {
        current_session_ts: "2026-12-02T10:00:00Z", previous_session_ts: "2026-12-01T10:00:00Z",
        current_score: 70, previous_score: 61, score_delta: 9,
        new_high: 0, new_medium: 0, new_low: 0, resolved_high: 0, resolved_medium: 0, resolved_low: 0,
        scan_errors_new_count: 0, scan_errors_resolved_count: 0,
        new_findings_sample: [], resolved_findings_sample: [], severity_transitions: [],
        new_total: 0, resolved_total: 0,
        calibration_profile: "lenient", calibration_recorded: false, calibration_note: NOTE,
      },
      loading: false,
      error: null,
    }
    const { TrendsPage } = await import("@/pages/trends")
    render(<TrendsPage />)
    expect(screen.getByText(NOTE)).toBeInTheDocument()
    cleanup()

    // Compare: each side carries its own note, never the other side's.
    const side = (id: string, score: number, cal: Record<string, unknown>) => ({
      scan_id: id, scanned_at: "2026-12-01T10:00:00Z", score, subscores: {}, rating: "FAIR", ...cal,
    })
    compareReturn = {
      data: {
        scan_a: side("a", 50, { calibration_profile: "lenient", calibration_recorded: false, calibration_note: NOTE }),
        scan_b: side("b", 55, { calibration_profile: "strict", calibration_recorded: false, calibration_note: NOTE_B }),
        score_delta: 5, subscore_deltas: {}, added_findings: [], removed_findings: [],
        changed_endpoints: [], endpoints_only_in_a: [], endpoints_only_in_b: [], hardware_drift: [],
      },
      loading: false,
      error: null,
    }
    const { ComparePage } = await import("@/pages/compare")
    render(
      <MemoryRouter initialEntries={["/compare?a=a&b=b"]}>
        <ComparePage />
      </MemoryRouter>,
    )
    expect(screen.getByText(NOTE)).toBeInTheDocument()
    expect(screen.getByText(NOTE_B)).toBeInTheDocument()
    cleanup()

    // Print / Export view.
    scanDataReturn = {
      data: scanFixture({ calibration_profile: "lenient", calibration_recorded: false, calibration_note: NOTE }),
      loading: false,
      error: null,
    }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(screen.getByText(NOTE)).toBeInTheDocument()
  })

  it("trends panel names the recorded calibration and shows the API's calibration-change note (258 WR-05)", async () => {
    const CHANGE = "API CHANGE NOTE 258: scored under different calibrations."
    trendsReturn = {
      data: {
        current_session_ts: "2026-12-02T10:00:00Z", previous_session_ts: "2026-12-01T10:00:00Z",
        current_score: 60, previous_score: 80, score_delta: -20,
        new_high: 0, new_medium: 0, new_low: 0, resolved_high: 0, resolved_medium: 0, resolved_low: 0,
        scan_errors_new_count: 0, scan_errors_resolved_count: 0,
        new_findings_sample: [], resolved_findings_sample: [], severity_transitions: [],
        new_total: 0, resolved_total: 0,
        calibration_profile: "strict", calibration_recorded: true, calibration_note: null,
        previous_calibration_profile: "balanced", previous_calibration_recorded: true,
        calibration_changed: true, calibration_change_note: CHANGE,
      },
      loading: false,
      error: null,
    }
    const { TrendsPage } = await import("@/pages/trends")
    const view = render(<TrendsPage />)
    expect(screen.getByText("Calibration: strict")).toBeInTheDocument()
    expect(screen.getByText(CHANGE)).toBeInTheDocument()
    cleanup()

    // Same calibration on both sides: no change note renders.
    trendsReturn = {
      ...trendsReturn,
      data: { ...(trendsReturn.data as object), calibration_changed: false, calibration_change_note: null },
    }
    const again = render(<TrendsPage />)
    expect(again.container.querySelector("[data-calibration-change-note]")).toBeNull()
    expect(view).toBeTruthy()
  })
})
