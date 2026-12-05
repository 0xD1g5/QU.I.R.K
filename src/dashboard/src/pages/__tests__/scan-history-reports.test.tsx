/**
 * Phase 251 Plan 08 (RPT-07; D-06, D-07, UI-1): Scan History's per-row Reports dialog.
 */
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { render, cleanup, screen, fireEvent, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

let listReturn: { sessions: unknown[]; loading: boolean; error: string | null }
vi.mock("@/hooks/useScanList", () => ({ useScanList: () => listReturn }))
vi.mock("@/components/ScanCoverageChip", () => ({ ScanCoverageChip: () => null }))

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({ fetchApi: (...a: unknown[]) => fetchApiMock(...a) }))

const base = {
  scanned_at: "2026-12-01T10:00:00Z", total_endpoints: 5, score: 61, calibration: "strict",
  target: "10.0.0.1", rating: "FAIR", status: "complete", profile: "deep", job_id: "j1",
  finding_counts: { high: 1, medium: 1, low: 1 },
}

const mixed = {
  scan_time: "2026-12-01T10:00:00Z",
  stamp: "20261201-100000",
  formats: {
    html: { available: true, reason: null },
    pdf: { available: false, reason: "PDF engine not installed." },
    docx: { available: false, reason: null },
    "cbom-json": { available: true, reason: null },
    "cbom-xml": { available: false, reason: "No XML CBOM." },
  },
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })
}

async function renderPage(sessions: unknown[]) {
  listReturn = { sessions, loading: false, error: null }
  const { ScanHistoryPage } = await import("@/pages/scan-history")
  render(
    <MemoryRouter initialEntries={["/scans"]}>
      <ScanHistoryPage />
    </MemoryRouter>,
  )
}

const MANIFEST_URL = "/api/scans/s%2F1/reports/manifest"

beforeEach(() => {
  fetchApiMock.mockReset()
  URL.createObjectURL = vi.fn(() => "blob:fake")
  URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

const trigger = () => screen.getByRole("button", { name: /^Reports for scan/ })

describe("ScanHistoryPage Reports dialog (RPT-07)", () => {
  it("requests no manifest on page load and exactly one on open", async () => {
    fetchApiMock.mockResolvedValue(json(mixed))
    await renderPage([{ ...base, scan_id: "s/1" }])
    expect(fetchApiMock).not.toHaveBeenCalled()
    fireEvent.click(trigger())
    await screen.findByRole("button", { name: "Download HTML" })
    expect(fetchApiMock).toHaveBeenCalledTimes(1)
    expect(fetchApiMock.mock.calls[0][0]).toBe(MANIFEST_URL)
  })

  it("enables available formats and links a disabled format to its reason", async () => {
    fetchApiMock.mockResolvedValue(json(mixed))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    const html = await screen.findByRole("button", { name: "Download HTML" })
    expect(html).not.toBeDisabled()
    expect(screen.getByRole("button", { name: "Download CBOM (JSON)" })).not.toBeDisabled()
    const pdf = screen.getByRole("button", { name: "Download PDF" })
    expect(pdf).toBeDisabled()
    const id = pdf.getAttribute("aria-describedby")!
    expect(document.getElementById(id)!.textContent).toBe("PDF engine not installed.")
    const docx = screen.getByRole("button", { name: "Download DOCX" })
    expect(document.getElementById(docx.getAttribute("aria-describedby")!)!.textContent)
      .toBe("This report was not written for this scan.")
  })

  it("downloads a format through fetchApi and a blob, then says Download started.", async () => {
    fetchApiMock.mockImplementation(async (url: string) =>
      url.endsWith("/manifest") ? json(mixed) : new Response("<html/>", { status: 200 }))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    fireEvent.click(await screen.findByRole("button", { name: "Download HTML" }))
    await waitFor(() => expect(screen.getByText("Download started.")).toBeTruthy())
    expect(fetchApiMock).toHaveBeenCalledWith("/api/scans/s%2F1/reports/html")
    expect(URL.createObjectURL).toHaveBeenCalled()
    expect(screen.getByText("Download started.").getAttribute("role")).toBe("status")
  })

  it("shows the server detail as an alert when a download 404s", async () => {
    fetchApiMock.mockImplementation(async (url: string) =>
      url.endsWith("/manifest") ? json(mixed) : json({ detail: "File vanished" }, 404))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    fireEvent.click(await screen.findByRole("button", { name: "Download HTML" }))
    const alert = await screen.findByText("Download failed: File vanished")
    expect(alert.getAttribute("role")).toBe("alert")
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it("treats a manifest 404 as no reports with the server-missing reason on every row", async () => {
    fetchApiMock.mockResolvedValue(json({ detail: "nope" }, 404))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    await screen.findByText("This scan has no report files. The reason is shown next to each format.")
    expect(screen.getAllByText("No report files were found for this scan on the server.")).toHaveLength(5)
    expect(screen.getByRole("button", { name: "Download HTML" })).toBeDisabled()
  })

  it("shows a load error, not no-reports, on a 500 and Reload refetches", async () => {
    fetchApiMock.mockResolvedValueOnce(json({ detail: "boom" }, 500))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    const alert = await screen.findByText(/The report list could not be loaded \(HTTP 500\)/)
    expect(alert.closest("[role=alert]")).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Download HTML" })).toBeNull()
    expect(screen.queryByText(/This scan has no report files/)).toBeNull()
    fetchApiMock.mockResolvedValueOnce(json(mixed))
    fireEvent.click(screen.getByRole("button", { name: "Reload Report List" }))
    await screen.findByRole("button", { name: "Download HTML" })
    expect(fetchApiMock).toHaveBeenCalledTimes(2)
  })

  it("shows the running-scan line for a running scan", async () => {
    fetchApiMock.mockResolvedValue(json(mixed))
    await renderPage([{ ...base, scan_id: "s/1", status: "running" }])
    fireEvent.click(trigger())
    await screen.findByText("This scan is still running. Reports appear here when it finishes.")
  })

  it("moves focus to the dialog title on open and back to the row trigger on close", async () => {
    fetchApiMock.mockResolvedValue(json(mixed))
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    const dialog = await screen.findByRole("dialog")
    await waitFor(() => expect(document.activeElement).toBe(within(dialog).getByRole("heading", { name: "Reports" })))
    fireEvent.click(within(dialog).getByRole("button", { name: "Close Reports" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(trigger()))
  })

  it("ignores a manifest response that arrives after the dialog closed", async () => {
    let resolve!: (r: Response) => void
    fetchApiMock.mockReturnValue(new Promise<Response>((r) => { resolve = r }))
    const err = vi.spyOn(console, "error").mockImplementation(() => {})
    await renderPage([{ ...base, scan_id: "s/1" }])
    fireEvent.click(trigger())
    const dialog = await screen.findByRole("dialog")
    expect(within(dialog).getByRole("status", { name: "Loading reports" })).toBeTruthy()
    fireEvent.click(within(dialog).getByRole("button", { name: "Close Reports" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    resolve(json(mixed))
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.queryByRole("button", { name: "Download HTML" })).toBeNull()
    expect(err).not.toHaveBeenCalled()
    err.mockRestore()
  })

  it("renders a Reports button before Clone on running and incomplete rows too", async () => {
    await renderPage([
      { ...base, scan_id: "a", status: "running" },
      { ...base, scan_id: "b", status: "incomplete" },
    ])
    expect(screen.getAllByRole("button", { name: /^Reports for scan/ })).toHaveLength(2)
  })
})
