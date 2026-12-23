/**
 * 267-02 D-14: a merged skipped-surface line names the sensor that skipped it.
 * For a merged coverage skip `host` is the scanner label (for example
 * `db_scanner`), so a line without the sensor id cannot say which sensor's
 * segment lost coverage (258 UAT re-run, item 4). The sensor id comes first;
 * a skip with no sensor id or no host falls back without an empty dash.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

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

function merge(coverage_skips: unknown[]) {
  return {
    scan_id: "merge-1", merged_at: "2026-12-02T00:00:00Z", score: 61, endpoint_count: 2,
    sensor_count: 2, coverage_warning: null, per_segment_scores: {},
    calibration_profile: "strict", calibration_recorded: true, calibration_note: null,
    coverage_skips, sensors_without_skip_reporting: [],
  }
}

async function skipLines(coverage_skips: unknown[]) {
  mergeReturn = merge(coverage_skips)
  const { ExecutivePage } = await import("@/pages/executive")
  render(
    <MemoryRouter>
      <ExecutivePage />
    </MemoryRouter>,
  )
  await waitFor(() => expect(fetchApiMock).toHaveBeenCalledWith("/api/reports/latest/manifest"))
  const section = screen.getByRole("region", { name: "Skipped surfaces (not scanned)" })
  return within(section).getAllByRole("listitem").map((li) => li.textContent)
}

afterEach(() => cleanup())

describe("Executive merged skipped surfaces name the sensor (267 D-14)", () => {
  it("merged skip line starts with the sensor id, then the scanner and category", async () => {
    expect(await skipLines([
      { sensor_id: "uat258-sensor-a", segment: "dmz-east", host: "db_scanner", category: "targets_unreachable" },
    ])).toEqual([
      "uat258-sensor-a — db_scanner — failed or no target answered (segment dmz-east)",
    ])
  })

  it("merged skip line without a sensor id keeps the host and category", async () => {
    expect(await skipLines([
      { sensor_id: null, segment: null, host: "db_scanner", category: "targets_unreachable" },
    ])).toEqual(["db_scanner — failed or no target answered"])
  })

  it("merged skip line with a sensor id and no host names only the sensor", async () => {
    expect(await skipLines([
      { sensor_id: "uat258-sensor-a", segment: "dmz-east", host: null, category: "targets_unreachable" },
    ])).toEqual(["uat258-sensor-a — failed or no target answered (segment dmz-east)"])
  })

  it("merged skip line with neither sensor id nor host reads unknown host", async () => {
    expect(await skipLines([
      { category: "targets_unreachable" },
    ])).toEqual(["unknown host — failed or no target answered"])
  })
})
