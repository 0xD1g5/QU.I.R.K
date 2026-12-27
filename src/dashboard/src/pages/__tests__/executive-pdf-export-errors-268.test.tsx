import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/react"

// Phase 268 D-05: Export PDF failures say what actually went wrong; the Playwright
// hint appears only when the server says the browser is missing (503, no detail).

vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => ({ selectedScanId: null, setSelectedScanId: () => {} }),
}))
vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => ({
    data: {
      meta: { scan_id: "2026-11-10T10:07:00", scan_run_id: "2026-11-10T10:00:00.123456+00:00", scanned_at: "2026-11-19T22:59:00Z", total_endpoints: 0, total_findings: 0 },
      score: {
        score: 19, rating: "POOR",
        subscores: { hygiene: 0, modern_tls: 0, identity_trust: 0, agility_signals: 0, data_at_rest: 0, data_in_motion: 0 },
        drivers: [],
      },
      confidence: { confidence_score: 89, confidence_rating: "HIGH", factor_breakdown: {} },
      findings: [],
      partial_failures: [],
    },
    loading: false,
    error: null,
  }),
}))

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({
  fetchApi: (...args: unknown[]) => fetchApiMock(...args),
}))
vi.mock("@/components/RegressionAlertChip", () => ({
  RegressionAlertChip: () => null,
}))

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

type PdfReply = { status: number; body: unknown } | "reject" | "ok"

function setPdfReply(reply: PdfReply) {
  fetchApiMock.mockImplementation(async (url: string) => {
    if (url !== "/api/export/pdf") {
      // manifest fetch on mount must stay well-formed or vitest exits 1
      return { ok: true, json: async () => (url === "/api/reports/latest/manifest" ? { formats: {} } : {}) }
    }
    if (reply === "reject") throw new TypeError("Failed to fetch")
    if (reply === "ok") return { ok: true, status: 200, blob: async () => new Blob(["%PDF-1.4"]) }
    return { ok: false, status: reply.status, json: async () => reply.body }
  })
}

beforeEach(() => {
  fetchApiMock.mockReset()
  vi.stubGlobal("URL", Object.assign(
    class extends URL {},
    { createObjectURL: () => "blob:fake", revokeObjectURL: () => {} },
  ))
  vi.stubGlobal("ResizeObserver", ResizeObserverStub)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function exportAlert(reply: PdfReply): Promise<HTMLElement> {
  setPdfReply(reply)
  const { ExecutivePage } = await import("@/pages/executive")
  render(<ExecutivePage />)
  fireEvent.click(screen.getByRole("button", { name: /export pdf/i }))
  return await screen.findByRole("alert")
}

const RELOAD = "The selected scan could not be exported. Reload the page, then export again."
const SERVER = "PDF export failed on the server. Check the server log, then export again."
const HINT = "PDF export failed. Ensure Playwright is installed: playwright install chromium"

describe("ExecutivePage — Export PDF failure messages (268-05)", () => {
  it("shows the server's not-found message for a scan that no longer exists without mentioning Playwright", async () => {
    const alert = await exportAlert({ status: 404, body: { detail: "[QRK-DASHBOARD-005] Scan not found." } })
    expect(alert.textContent).toBe("[QRK-DASHBOARD-005] Scan not found.")
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("shows a 400 detail verbatim", async () => {
    const alert = await exportAlert({ status: 400, body: { detail: "[QRK-DASHBOARD-004] Bad scan id." } })
    expect(alert.textContent).toBe("[QRK-DASHBOARD-004] Bad scan id.")
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("shows a 409 detail verbatim when the latest scan changed", async () => {
    const alert = await exportAlert({ status: 409, body: { detail: "[QRK-DASHBOARD-016] Latest scan changed." } })
    expect(alert.textContent).toBe("[QRK-DASHBOARD-016] Latest scan changed.")
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("tells the operator to reload when a 422 carries a list detail", async () => {
    const alert = await exportAlert({ status: 422, body: { detail: [{ msg: "bad" }] } })
    expect(alert.textContent).toBe(RELOAD)
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("shows the Playwright hint only for a 503 with no detail", async () => {
    const alert = await exportAlert({ status: 503, body: {} })
    expect(alert.textContent).toBe(HINT)
    expect(alert.textContent).toMatch(/playwright/i)
  })

  it("shows a 503 detail verbatim instead of the Playwright hint", async () => {
    const alert = await exportAlert({ status: 503, body: { detail: "[QRK-DASHBOARD-012] Render timed out." } })
    expect(alert.textContent).toBe("[QRK-DASHBOARD-012] Render timed out.")
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("points to the server log for a 500 with no detail", async () => {
    const alert = await exportAlert({ status: 500, body: null })
    expect(alert.textContent).toBe(SERVER)
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("says the server could not be reached when the request itself fails", async () => {
    const alert = await exportAlert("reject")
    expect(alert.textContent).toBe(
      "PDF export failed: the dashboard server could not be reached. Check that it is running, then export again.",
    )
    expect(alert.textContent).not.toMatch(/playwright/i)
  })

  it("reports a saved PDF as a status message with no alert", async () => {
    setPdfReply("ok")
    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)
    fireEvent.click(screen.getByRole("button", { name: /export pdf/i }))
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toContain("PDF saved to ~/Downloads/quirk-report-")
    })
    expect(screen.queryByRole("alert")).toBeNull()
  })
})
