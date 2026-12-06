import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"
import { LifecycleEventRow } from "../LifecycleEventRow"
import type { HardwareDriftEventItem } from "@/types/api"

// Phase 253 D-07 (HWSURF-02, SC#2) — a drift event whose event_type or direction the dashboard does
// not know (a newer server, or a DB row written by a newer scanner) must render a fallback row with
// the raw value as its label, never throw and take the whole /hardware page down with it.

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => ({ data: { hardware_findings: [] }, loading: false, error: null }),
}))
vi.mock("@/hooks/useHardwareDrift", () => ({
  useHardwareDrift: () => driftReturn,
}))
vi.mock("@/hooks/useVendorPqcTrends", () => ({
  useVendorPqcTrends: () => ({ data: { events: [], truncated: false }, loading: false, error: null }),
}))

let driftReturn: { data: unknown; loading: boolean; error: string | null }

const UNKNOWN_EVENT = {
  host: "10.30.0.7",
  port: 502,
  vendor: "Siemens",
  model: "S7-1500",
  event_type: "pqc_status_changed",
  old_value: "partial",
  new_value: "unsupported",
  direction: "sideways",
  detected_at: "2026-11-30T12:00:00Z",
  is_partial_scan: false,
} as unknown as HardwareDriftEventItem

afterEach(() => {
  cleanup()
})

describe("LifecycleEventRow — unknown event_type / direction fallback", () => {
  it("renders an unknown event type and direction without throwing", () => {
    render(<LifecycleEventRow event={UNKNOWN_EVENT} />)
    expect(screen.getByText("pqc_status_changed")).toBeInTheDocument()
    expect(screen.getByText("sideways")).toBeInTheDocument()
    expect(screen.getByText("10.30.0.7:502")).toBeInTheDocument()
  })

  it("renders the hardware page with an unknown drift event", async () => {
    driftReturn = {
      data: {
        has_prior_scan: true,
        latest_scan_at: "2026-11-30T12:00:00Z",
        latest_events: [UNKNOWN_EVENT],
        historical_events: [],
        historical_truncated: false,
      },
      loading: false,
      error: null,
    }
    const { HardwarePage } = await import("@/pages/hardware")
    render(<HardwarePage />)
    expect(screen.getByText("pqc_status_changed")).toBeInTheDocument()
    expect(screen.getByText("sideways")).toBeInTheDocument()
  })
})
