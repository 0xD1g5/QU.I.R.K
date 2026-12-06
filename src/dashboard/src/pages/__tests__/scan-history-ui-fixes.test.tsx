/**
 * Phase 251 UI review fixes: Reports dialog focus, stale status, h1 focus target, copy.
 * jsdom cannot show focus loss on a disabled button, so (as in Phase 250) the busy
 * button must be aria-disabled and not natively disabled.
 */
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { render, cleanup, screen, fireEvent, waitFor, act } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let listReturn: { sessions: unknown[]; loading: boolean; error: string | null }
vi.mock("@/hooks/useScanList", () => ({ useScanList: () => listReturn }))
vi.mock("@/components/ScanCoverageChip", () => ({ ScanCoverageChip: () => null }))

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({ fetchApi: (...a: unknown[]) => fetchApiMock(...a) }))

const row = {
  scan_id: "s1", scanned_at: "2026-12-01T10:00:00Z", total_endpoints: 5, score: 61, calibration: "strict",
  target: "10.0.0.1", rating: "FAIR", status: "complete", profile: "deep", job_id: "j1",
  finding_counts: { high: 1, medium: 1, low: 1 },
}
const manifest = {
  scan_time: "2026-12-01T10:00:00Z", stamp: "s",
  formats: {
    html: { available: true, reason: null },
    pdf: { available: false, reason: "no" },
    docx: { available: false, reason: null },
    "cbom-json": { available: true, reason: null },
    "cbom-xml": { available: false, reason: null },
  },
}
const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } })

let release: (r: Response) => void = () => {}
function installHungDownload() {
  fetchApiMock.mockImplementation((url: string) =>
    url.endsWith("/manifest") ? Promise.resolve(json(manifest)) : new Promise<Response>((res) => { release = res }))
}

async function renderPage(sessions: unknown[]) {
  listReturn = { sessions, loading: false, error: null }
  const { ScanHistoryPage } = await import("@/pages/scan-history")
  const view = render(<MemoryRouter><ScanHistoryPage /></MemoryRouter>)
  return { view, ScanHistoryPage }
}

beforeEach(() => {
  fetchApiMock.mockReset()
  URL.createObjectURL = vi.fn(() => "blob:fake")
  URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe("Reports dialog UI review fixes", () => {
  it("keeps the in-flight download button focusable (aria-disabled, not disabled) and ignores clicks", async () => {
    installHungDownload()
    await renderPage([row])
    fireEvent.click(screen.getByRole("button", { name: /^Reports for scan/ }))
    const btn = await screen.findByRole("button", { name: "Download HTML" })
    btn.focus()
    fireEvent.click(btn)
    const busy = await screen.findByRole("button", { name: /Downloading/ })
    expect(busy).toBe(btn)
    expect(busy).not.toBeDisabled()
    expect(busy.getAttribute("aria-disabled")).toBe("true")
    expect(document.activeElement).toBe(busy)
    const calls = fetchApiMock.mock.calls.length
    fireEvent.click(busy)
    expect(fetchApiMock.mock.calls.length).toBe(calls)
    release(new Response("x", { status: 200 }))
    await waitFor(() => expect(screen.getByText("Download started.")).toBeTruthy())
  })

  it("does not show a previous session's download status after close and reopen", async () => {
    installHungDownload()
    await renderPage([row])
    fireEvent.click(screen.getByRole("button", { name: /^Reports for scan/ }))
    fireEvent.click(await screen.findByRole("button", { name: "Download HTML" }))
    await screen.findByRole("button", { name: /Downloading/ })
    fireEvent.click(screen.getByRole("button", { name: "Close Reports" }))
    fireEvent.click(screen.getByRole("button", { name: /^Reports for scan/ }))
    await screen.findByRole("button", { name: /Download CBOM \(JSON\)/ })
    await act(async () => { release(new Response("x", { status: 200 })) })
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.queryByText("Download started.")).toBeNull()
  })

  it("focuses the page h1 when the dialog's row disappears while it is open", async () => {
    installHungDownload()
    const { view, ScanHistoryPage } = await renderPage([row])
    fireEvent.click(screen.getByRole("button", { name: /^Reports for scan/ }))
    await screen.findByRole("button", { name: "Download HTML" })
    listReturn = { sessions: [], loading: false, error: null }
    view.rerender(<MemoryRouter><ScanHistoryPage /></MemoryRouter>)
    const h1 = screen.getByRole("heading", { level: 1, name: "Scan History" })
    expect(h1.getAttribute("tabindex")).toBe("-1")
    await waitFor(() => expect(document.activeElement).toBe(h1))
  })

  it("empty state names New Scan and quirk --config FILE", async () => {
    await renderPage([])
    expect(screen.getByText(
      "No scans yet — open New Scan in the dashboard, or run quirk --config FILE from a terminal, to see history here.",
    )).toBeTruthy()
  })
})
