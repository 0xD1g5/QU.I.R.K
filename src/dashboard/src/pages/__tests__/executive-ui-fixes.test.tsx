/** Phase 251 UI review fixes on the Executive download group. */
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let selectedScanId: string | null = "A"
vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => ({ selectedScanId, setSelectedScanId: () => {} }),
}))
vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => ({
    data: {
      meta: { scan_id: "1", scanned_at: "2026-05-15T00:00:00Z", total_endpoints: 0, total_findings: 0 },
      score: {
        score: 50, rating: "Moderate",
        subscores: { hygiene: 0, modern_tls: 0, identity_trust: 0, agility_signals: 0, data_at_rest: 0, data_in_motion: 0 },
        drivers: [],
      },
      confidence: { confidence_score: 0, confidence_rating: "LOW", factor_breakdown: {} },
      findings: [], partial_failures: [],
    },
    loading: false, error: null,
  }),
}))
const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({ fetchApi: (...a: unknown[]) => fetchApiMock(...a) }))
vi.mock("@/components/RegressionAlertChip", () => ({ RegressionAlertChip: () => null }))

const manifest = {
  scan_time: "2026-09-14T09:12:00Z", stamp: "s",
  formats: Object.fromEntries(["html", "pdf", "docx", "cbom-json", "cbom-xml"].map((k) => [k, { available: true, reason: null }])),
}
let release: (r: unknown) => void = () => {}
let failDownload = false

beforeEach(() => {
  selectedScanId = "A"
  failDownload = false
  fetchApiMock.mockReset()
  fetchApiMock.mockImplementation((url: string) => {
    if (url.endsWith("/manifest")) return Promise.resolve({ ok: true, status: 200, json: async () => manifest })
    if (failDownload) return Promise.resolve({ ok: false, status: 500, json: async () => ({ detail: "boom" }) })
    return new Promise((res) => { release = res })
  })
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })
  URL.createObjectURL = vi.fn(() => "blob:x")
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe("ExecutivePage UI review fixes", () => {
  it("keeps a busy download button focusable: aria-disabled, not disabled, click ignored", async () => {
    const { ExecutivePage } = await import("@/pages/executive")
    render(<MemoryRouter><ExecutivePage /></MemoryRouter>)
    const btn = await screen.findByRole("button", { name: "HTML" })
    btn.focus()
    fireEvent.click(btn)
    const busy = await screen.findByRole("button", { name: /Preparing/ })
    expect(busy).not.toBeDisabled()
    expect(busy.getAttribute("aria-disabled")).toBe("true")
    expect(document.activeElement).toBe(busy)
    const n = fetchApiMock.mock.calls.length
    fireEvent.click(busy)
    expect(fetchApiMock.mock.calls.length).toBe(n)
    release({ ok: true, blob: async () => new Blob(["x"]) })
    await waitFor(() => expect(screen.queryByRole("button", { name: /Preparing/ })).toBeNull())
  })

  it("clears the download failure message when the selected scan changes", async () => {
    failDownload = true
    const { ExecutivePage } = await import("@/pages/executive")
    const view = render(<MemoryRouter><ExecutivePage /></MemoryRouter>)
    fireEvent.click(await screen.findByRole("button", { name: "HTML" }))
    await screen.findByText("Download failed: boom")
    selectedScanId = "B"
    view.rerender(<MemoryRouter><ExecutivePage /></MemoryRouter>)
    await screen.findByRole("button", { name: "HTML" })
    expect(screen.queryByText("Download failed: boom")).toBeNull()
  })

  it("lets the header control group wrap", async () => {
    const { ExecutivePage } = await import("@/pages/executive")
    render(<MemoryRouter><ExecutivePage /></MemoryRouter>)
    const group = (await screen.findByRole("group", { name: "Download report artifacts" })).parentElement!
    expect(group.className).toContain("flex-wrap")
  })
})
