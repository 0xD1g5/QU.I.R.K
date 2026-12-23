/**
 * Phase 258 CAL-03 / D-06 / D-04: the Executive page's merged view says what
 * was not scanned. /api/merge/latest sends the sensors' coverage-skip rows
 * (`coverage_skips`), the sensors whose version predates skip reporting
 * (`sensors_without_skip_reporting`, "not reported", never "no skips"), and
 * the merged view's calibration note. Category codes are shown in plain words.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

const MERGE_NOTE = "API MERGE NOTE 258: scored as balanced."

let mergeReturn: unknown = null

const FIXTURE = {
  meta: { scan_id: "scan-1", scanned_at: "2026-12-01T00:00:00Z", total_endpoints: 4, total_findings: 0 },
  score: {
    score: 72, rating: "GOOD", drivers: [],
    subscores: { hygiene: 20, modern_tls: 18, identity_trust: 15, agility_signals: 12, data_at_rest: 10, data_in_motion: 9 },
  },
  confidence: { confidence_score: 0.8, confidence_rating: "HIGH", factor_breakdown: {} },
  findings: [], certificates: [], cbom_components: [], roadmap: { nodes: [], edges: [] },
  identity_findings: [], motion_findings: [], dar_findings: [], hardware_findings: [],
  hardware_devices: [], partial_failures: [], excluded_cert_count: 0, projected_score: null,
}

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => ({ data: FIXTURE, loading: false, error: null }),
}))
vi.mock("@/hooks/useMergeLatest", () => ({
  useMergeLatest: () => ({ merge: mergeReturn, loading: false, error: null }),
}))
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ id: "general", label: "General", Icon: () => null, accentColor: "", navItem: null }),
}))
vi.mock("@/components/RegressionAlertChip", () => ({ RegressionAlertChip: () => null }))
const fetchApiMock = vi.fn().mockImplementation(() =>
  Promise.resolve({ ok: false, status: 404, json: async () => ({}) }),
)
vi.mock("@/lib/api", () => ({ fetchApi: (...args: unknown[]) => fetchApiMock(...args) }))

function merge(extra: Record<string, unknown>) {
  return {
    scan_id: "merge-1", merged_at: "2026-12-02T00:00:00Z", score: 70, endpoint_count: 3,
    sensor_count: 2, coverage_warning: null, per_segment_scores: { dmz: 71, ot: 64 },
    calibration_profile: "balanced", calibration_recorded: true, calibration_note: null,
    coverage_skips: [], sensors_without_skip_reporting: [],
    ...extra,
  }
}

async function renderPage(m: unknown) {
  mergeReturn = m
  const { ExecutivePage } = await import("@/pages/executive")
  const view = render(
    <MemoryRouter>
      <ExecutivePage />
    </MemoryRouter>,
  )
  await waitFor(() => expect(fetchApiMock).toHaveBeenCalledWith("/api/reports/latest/manifest"))
  return view
}

afterEach(() => cleanup())

describe("Executive merged view skipped surfaces (258 D-06)", () => {
  it("merged view lists each skipped surface with its segment and category", async () => {
    await renderPage(merge({
      calibration_recorded: false,
      calibration_note: MERGE_NOTE,
      coverage_skips: [
        { sensor_id: "s1", segment: "dmz", host: "10.0.0.5", category: "missing_credentials" },
        { sensor_id: "s2", segment: "ot", host: "plc.ot.local", category: "missing_binary" },
      ],
    }))
    const section = screen.getByRole("region", { name: "Skipped surfaces (not scanned)" })
    const items = within(section).getAllByRole("listitem").map((li) => li.textContent)
    expect(items).toEqual([
      "s1 — 10.0.0.5 — missing credentials (segment dmz)",
      "s2 — plc.ot.local — a required tool is not installed on the sensor (segment ot)",
    ])
    // Raw category codes never reach the user.
    expect(section.textContent).not.toMatch(/missing_credentials|missing_binary/)
    expect(screen.getByText(MERGE_NOTE)).toBeInTheDocument()
  })

  it("merged view names sensors whose version does not report skipped surfaces", async () => {
    await renderPage(merge({ sensors_without_skip_reporting: ["sensor-old-1", "sensor-old-2"] }))
    const section = screen.getByRole("region", { name: "Skipped surfaces (not scanned)" })
    const items = within(section).getAllByRole("listitem").map((li) => li.textContent)
    expect(items).toEqual([
      "sensor-old-1 — Sensor version does not report skipped surfaces",
      "sensor-old-2 — Sensor version does not report skipped surfaces",
    ])
  })

  it("merged view with no skips and every sensor reporting adds no skipped-surfaces section", async () => {
    const view = await renderPage(merge({}))
    expect(screen.queryByText("Skipped surfaces (not scanned)")).not.toBeInTheDocument()
    expect(view.container.textContent).not.toMatch(/does not report skipped surfaces/)
  })
})
