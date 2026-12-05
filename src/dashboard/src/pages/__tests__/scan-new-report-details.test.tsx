/**
 * Phase 250 Plan 11 (PARITY-10; D-01, D-02, A-03): Additional IPs, Exclude and
 * the Report details collapsible on New Scan.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { setupServer } from "msw/node"
import { http, HttpResponse } from "msw"
import { MemoryRouter } from "react-router-dom"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ name: "General", slug: "general", preset: null }),
}))
vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => ({ selectedScanId: null, setSelectedScanId: vi.fn() }),
}))

const server = setupServer(
  http.get("*/api/config/effective", () =>
    HttpResponse.json({ sections: [], raw: {}, redacted_field_count: 0 }),
  ),
  http.get("*/api/connectors/availability", () =>
    HttpResponse.json({ connectors: [] }),
  ),
)
beforeAll(() => server.listen({ onUnhandledRequest: "bypass" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

import { ScanNewPage } from "@/pages/scan-new"
import { AdvancedPanel } from "@/components/AdvancedPanel"

function renderPage() {
  return render(
    <MemoryRouter>
      <ScanNewPage />
    </MemoryRouter>,
  )
}

function captureJobs(status = 200, responseBody: Record<string, unknown> = { job_id: "j1", status: "queued" }) {
  const captured: { body: Record<string, unknown> | null } = { body: null }
  server.use(
    http.post("*/api/jobs", async ({ request }) => {
      captured.body = (await request.json()) as Record<string, unknown>
      return HttpResponse.json(responseBody, { status })
    }),
  )
  return captured
}

function typeTargets() {
  fireEvent.change(screen.getByLabelText("Targets"), { target: { value: "192.168.1.5" } })
}

describe("ScanNewPage - Additional IPs, Exclude and Report details (PARITY-10)", () => {
  it("an untouched form sends no include, exclude or assessment keys", async () => {
    const captured = captureJobs()
    renderPage()
    typeTargets()
    fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body).not.toHaveProperty("include_ips")
    expect(captured.body).not.toHaveProperty("exclude_ips")
    expect(captured.body).not.toHaveProperty("assessment")
  })

  it("sends parsed Additional IPs and Exclude lists", async () => {
    const captured = captureJobs()
    renderPage()
    typeTargets()
    fireEvent.change(document.getElementById("include_ips") as HTMLElement, {
      target: { value: "10.0.5.20,\n10.0.5.21" },
    })
    fireEvent.change(document.getElementById("exclude_ips") as HTMLElement, {
      target: { value: "10.0.5.0/30, printer.corp.example" },
    })
    fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body?.include_ips).toEqual(["10.0.5.20", "10.0.5.21"])
    expect(captured.body?.exclude_ips).toEqual(["10.0.5.0/30", "printer.corp.example"])
  })

  it("shows a server 422 for exclude_ips under the Exclude field", async () => {
    captureJobs(422, {
      detail: [{ loc: ["body", "exclude_ips"], msg: "exclude_ips entry 'x/99' is not valid", type: "value_error" }],
    })
    renderPage()
    typeTargets()
    fireEvent.change(document.getElementById("exclude_ips") as HTMLElement, { target: { value: "x/99" } })
    fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
    const msg = await screen.findByText("exclude_ips entry 'x/99' is not valid")
    expect(msg.className).toContain("text-destructive")
    expect(document.getElementById("exclude_ips")?.parentElement?.contains(msg)).toBe(true)
    expect(document.getElementById("include_ips")?.parentElement?.contains(msg)).toBe(false)
  })

  it("sends only the Report details fields that were filled", async () => {
    const captured = captureJobs()
    renderPage()
    typeTargets()
    fireEvent.click(screen.getByText("Report details"))
    fireEvent.change(screen.getByLabelText("Assessment Name"), { target: { value: "Q4 review" } })
    fireEvent.change(screen.getByLabelText("Crown Jewels"), {
      target: { value: "db1.corp.example\n10.0.5.10, vault1" },
    })
    fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body?.assessment).toEqual({
      name: "Q4 review",
      crown_jewels: ["db1.corp.example", "10.0.5.10", "vault1"],
    })
  })

  it("renders Data Classification only in Report details", async () => {
    const captured = captureJobs()
    const { unmount } = render(
      <AdvancedPanel advanced={{}} onAdvancedChange={vi.fn()} presetState={null} disabled={false} />,
    )
    fireEvent.click(screen.getByText("Advanced"))
    expect(screen.queryByLabelText("Data Classification")).not.toBeInTheDocument()
    unmount()

    renderPage()
    typeTargets()
    fireEvent.click(screen.getByText("Report details"))
    fireEvent.click(screen.getByLabelText("Data Classification"))
    expect(screen.queryByText("Restricted")).not.toBeInTheDocument()
    expect(screen.getByRole("option", { name: "Regulated" })).toBeInTheDocument()
    fireEvent.click(screen.getByRole("option", { name: "Internal" }))
    fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body?.advanced).toEqual({ data_classification: "internal" })
  })

  it("shows a Set badge on the closed Report details trigger when a field is set", () => {
    renderPage()
    const trigger = screen.getByText("Report details").closest("button") as HTMLElement
    expect(trigger.textContent).not.toContain("Set")
    fireEvent.click(trigger)
    fireEvent.change(screen.getByLabelText("Report Owner"), { target: { value: "Security team" } })
    fireEvent.click(trigger)
    expect((screen.getByText("Report details").closest("button") as HTMLElement).textContent).toContain("Set")
  })
})
