import { describe, it, expect, afterEach, vi } from "vitest"
import { render, cleanup } from "@testing-library/react"
import { PrintErrorBoundary } from "@/components/PrintErrorBoundary"

// Phase 268 WR-01: a render-time throw in /print must publish a terminal error (status 0).

vi.mock("@/hooks/useScanData", () => ({
  // 200 body that parses but lacks `confidence`/`score`: the report JSX throws at render.
  useScanData: () => ({
    data: { meta: { scan_id: "x", scanned_at: "2026-11-10T10:00:00Z" } },
    loading: false,
    error: null,
    errorStatus: null,
  }),
}))
vi.mock("@/hooks/useQRAMMPrintData", () => ({
  useQRAMMPrintData: () => ({ scoreResult: null, complianceRows: null, loading: false, error: null }),
}))

function Boom(): never {
  throw new Error("render crash")
}

afterEach(() => {
  cleanup()
  document.body.removeAttribute("data-ready")
  document.body.removeAttribute("data-error-status")
})

describe("PrintErrorBoundary (WR-01)", () => {
  it("publishes data-ready=error with status 0 when a child throws", () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    render(<PrintErrorBoundary><Boom /></PrintErrorBoundary>)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    expect(document.body.getAttribute("data-error-status")).toBe("0")
  })

  it("removes both attributes on unmount", () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    const view = render(<PrintErrorBoundary><Boom /></PrintErrorBoundary>)
    view.unmount()
    expect(document.body.hasAttribute("data-ready")).toBe(false)
    expect(document.body.hasAttribute("data-error-status")).toBe(false)
  })

  it("renders healthy children untouched and sets nothing itself", () => {
    const view = render(<PrintErrorBoundary><p>fine</p></PrintErrorBoundary>)
    expect(view.getByText("fine")).toBeTruthy()
    expect(document.body.hasAttribute("data-ready")).toBe(false)
  })

  it("turns a real PrintPage render crash into the terminal error state", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    const { PrintPage } = await import("@/pages/print")
    render(<PrintErrorBoundary><PrintPage /></PrintErrorBoundary>)
    expect(document.body.getAttribute("data-ready")).toBe("error")
    expect(document.body.getAttribute("data-error-status")).toBe("0")
  })
})
