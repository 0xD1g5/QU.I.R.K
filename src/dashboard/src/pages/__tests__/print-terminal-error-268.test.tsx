import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"

// Phase 268 D-03/D-06: /print publishes a terminal error the PDF route can map.

let scanDataReturn: {
  data: unknown
  loading: boolean
  error: string | null
  errorStatus?: number | null
} = { data: null, loading: true, error: null, errorStatus: null }
let qrammReturn: {
  scoreResult: unknown
  complianceRows: unknown
  loading: boolean
  error: string | null
} = { scoreResult: null, complianceRows: null, loading: false, error: null }

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))
vi.mock("@/hooks/useQRAMMPrintData", () => ({
  useQRAMMPrintData: () => qrammReturn,
}))

function makeScan(scanId: string) {
  return {
    meta: { scan_id: scanId, scanned_at: "2026-11-10T10:00:00Z", total_endpoints: 0, total_findings: 0 },
    score: {
      score: 50, rating: "Moderate",
      subscores: { hygiene: 0, modern_tls: 0, identity_trust: 0, agility_signals: 0, data_at_rest: 0, data_in_motion: 0 },
      drivers: [],
    },
    confidence: { confidence_score: 0, confidence_rating: "Low", factor_breakdown: {} },
    findings: [],
    certificates: [],
    cbom_components: [],
    roadmap: { nodes: [], edges: [] },
    identity_findings: [],
    motion_findings: [],
    dar_findings: [],
  }
}

const MISMATCH_TEXT =
  "The latest scan changed after this page loaded, so this report would not match the screen. Reload the dashboard and export again."

function clearAttrs() {
  document.body.removeAttribute("data-ready")
  document.body.removeAttribute("data-error-status")
}

beforeEach(() => {
  clearAttrs()
  qrammReturn = { scoreResult: null, complianceRows: null, loading: false, error: null }
})
afterEach(() => {
  cleanup()
  clearAttrs()
  window.history.pushState({}, "", "/")
})

describe("PrintPage — terminal error state (268-05)", () => {
  it("marks the page as a terminal error with the HTTP status when the scan does not load", async () => {
    scanDataReturn = { data: null, loading: false, error: "x", errorStatus: 404 }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    expect(document.body.getAttribute("data-error-status")).toBe("404")
  })

  it("reports status 0 for a network failure that carries no HTTP status", async () => {
    scanDataReturn = { data: null, loading: false, error: "Failed to fetch", errorStatus: undefined }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    expect(document.body.getAttribute("data-error-status")).toBe("0")
  })

  it("refuses to render a different scan than the one the export expected", async () => {
    window.history.pushState({}, "", "/print?expect=2026-11-10T10:07:00")
    scanDataReturn = { data: makeScan("2026-11-10T11:00:00"), loading: false, error: null, errorStatus: null }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    expect(document.body.getAttribute("data-error-status")).toBe("409")
    expect(screen.getByText(MISMATCH_TEXT)).toBeTruthy()
    expect(screen.queryByText("Findings")).toBeNull()
  })

  it("prints normally when the scan matches the one the export expected", async () => {
    window.history.pushState({}, "", "/print?expect=2026-11-10T10:07:00")
    scanDataReturn = { data: makeScan("2026-11-10T10:07:00"), loading: false, error: null, errorStatus: null }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBe("true")
    expect(document.body.getAttribute("data-error-status")).toBeNull()
    expect(screen.queryByText(MISMATCH_TEXT)).toBeNull()
  })

  it("keeps the QRAMM gate: a QRAMM error is neither ready nor a terminal error", async () => {
    scanDataReturn = { data: makeScan("1"), loading: false, error: null, errorStatus: null }
    qrammReturn = { scoreResult: null, complianceRows: null, loading: false, error: "fetch failed" }
    const { PrintPage } = await import("@/pages/print")
    render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBeNull()
    expect(document.body.getAttribute("data-error-status")).toBeNull()
  })

  it("removes both attributes on unmount", async () => {
    scanDataReturn = { data: null, loading: false, error: "x", errorStatus: 404 }
    const { PrintPage } = await import("@/pages/print")
    const { unmount } = render(<PrintPage />)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    unmount()
    expect(document.body.getAttribute("data-ready")).toBeNull()
    expect(document.body.getAttribute("data-error-status")).toBeNull()
  })
})
