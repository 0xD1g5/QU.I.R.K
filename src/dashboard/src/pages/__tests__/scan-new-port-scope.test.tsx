/**
 * Phase 121-01 — scan-new port scope UI stubs (PORT-07, PORT-08).
 *
 * Tests are intentionally RED: the port scope RadioGroup does not exist in
 * scan-new.tsx yet. These stubs define the sampling points for Plans 02–03
 * which will make them green.
 *
 * Covers:
 * - Renders 4 RadioGroupItems: common, top1000, all, custom (PORT-07)
 * - Custom ports input absent until 'custom' selected (PORT-08)
 * - Custom ports input present after clicking 'custom' radio (PORT-08)
 * - nmap checkbox disabled when top1000 or all selected (PORT-08)
 * - nmap checkbox enabled when common or custom selected (PORT-08)
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, beforeEach, vi } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { http, HttpResponse } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"

// Mock fetchApi so MSW intercepts correctly in jsdom
vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

// Mock useVertical (used in ScanNewPage)
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ name: "General", slug: "general" }),
}))

// Mock useSelectedScan (navigation side-effects)
vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => ({ selectedScanId: null, setSelectedScanId: vi.fn() }),
}))

const server = setupServer()
beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

// Import the page under test (currently lacks port_scope UI — tests will fail RED)
import { ScanNewPage } from "@/pages/scan-new"

function renderPage() {
  return render(
    <MemoryRouter>
      <ScanNewPage />
    </MemoryRouter>,
  )
}

describe("ScanNewPage — port scope controls (PORT-07, PORT-08)", () => {
  it("renders 4 RadioGroupItems with values common, top1000, all, custom", () => {
    renderPage()
    // Each option must be present in the DOM (PORT-07)
    expect(screen.getByRole("radio", { name: /top 1000/i })).toBeDefined()
    expect(screen.getByRole("radio", { name: /common tls/i })).toBeDefined()
    expect(screen.getByRole("radio", { name: /all ports/i })).toBeDefined()
    expect(screen.getByRole("radio", { name: /custom/i })).toBeDefined()
  })

  it("custom ports input is absent when portScope is not 'custom'", () => {
    renderPage()
    // Default is top1000 — custom_ports input must NOT be in DOM (PORT-08)
    const customInput = document.getElementById("custom_ports")
    expect(customInput).toBeNull()
  })

  it("custom ports input is present after clicking the custom radio", () => {
    renderPage()
    // Click the custom radio (PORT-08)
    const customRadio = document.getElementById("scope-custom")
    if (!customRadio) throw new Error("scope-custom radio not found")
    fireEvent.click(customRadio)
    // After clicking, the custom_ports input must appear
    const customInput = document.getElementById("custom_ports")
    expect(customInput).not.toBeNull()
  })

  it("nmap checkbox is disabled when top1000 is selected", () => {
    renderPage()
    // Default is top1000 — checkbox should be disabled (PORT-08)
    const checkbox = document.getElementById("enable_nmap")
    if (!checkbox) throw new Error("enable_nmap checkbox not found")
    expect((checkbox as HTMLInputElement).disabled).toBe(true)
  })

  it("nmap checkbox is disabled when all is selected", () => {
    renderPage()
    const allRadio = document.getElementById("scope-all")
    if (!allRadio) throw new Error("scope-all radio not found")
    fireEvent.click(allRadio)
    const checkbox = document.getElementById("enable_nmap")
    if (!checkbox) throw new Error("enable_nmap checkbox not found")
    expect((checkbox as HTMLInputElement).disabled).toBe(true)
  })

  it("nmap checkbox is enabled when common is selected", () => {
    renderPage()
    const commonRadio = document.getElementById("scope-common")
    if (!commonRadio) throw new Error("scope-common radio not found")
    fireEvent.click(commonRadio)
    const checkbox = document.getElementById("enable_nmap")
    if (!checkbox) throw new Error("enable_nmap checkbox not found")
    expect((checkbox as HTMLInputElement).disabled).toBe(false)
  })

  it("nmap checkbox is enabled when custom is selected", () => {
    renderPage()
    const customRadio = document.getElementById("scope-custom")
    if (!customRadio) throw new Error("scope-custom radio not found")
    fireEvent.click(customRadio)
    const checkbox = document.getElementById("enable_nmap")
    if (!checkbox) throw new Error("enable_nmap checkbox not found")
    expect((checkbox as HTMLInputElement).disabled).toBe(false)
  })
})

// Phase 250 Plan 13 (PARITY-12; D-11, UI-7): remembered port scope.
const STORE_KEY = "quirk.newScan.portScope"
const RESTORED = "Restored from your last scan."

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <ScanNewPage />
    </MemoryRouter>,
  )
}

function submitForm() {
  fireEvent.change(screen.getByLabelText("Targets"), { target: { value: "10.0.0.1" } })
  fireEvent.click(screen.getByRole("button", { name: /^run scan$/i }))
}

describe("ScanNewPage - remembered port scope (D-11, UI-7)", () => {
  beforeEach(() => { window.localStorage.clear() })
  afterEach(() => { vi.restoreAllMocks(); window.localStorage.clear() })

  it("restores a remembered custom port scope", () => {
    window.localStorage.setItem(STORE_KEY, JSON.stringify({ scope: "custom", customPorts: "443,8443" }))
    renderAt("/scan/new")
    expect(screen.getByRole("radio", { name: /custom/i })).toBeChecked()
    expect(document.getElementById("custom_ports")).toHaveValue("443,8443")
    expect(screen.getByText(RESTORED)).toBeInTheDocument()
  })

  it("remembers the port scope only after a successful submit", async () => {
    server.use(http.post("*/api/jobs", () => HttpResponse.json({ detail: [{ msg: "bad", loc: ["body", "custom_ports"] }] }, { status: 422 })))
    renderAt("/scan/new")
    fireEvent.click(document.getElementById("scope-custom") as HTMLElement)
    fireEvent.change(document.getElementById("custom_ports") as HTMLElement, { target: { value: "9443" } })
    submitForm()
    await screen.findByText("bad")
    expect(window.localStorage.getItem(STORE_KEY)).toBeNull()
    server.use(http.post("*/api/jobs", () => HttpResponse.json({ job_id: "j1", status: "queued" }, { status: 201 })))
    fireEvent.click(screen.getByRole("button", { name: /^run scan$/i }))
    await waitFor(() => expect(window.localStorage.getItem(STORE_KEY)).not.toBeNull())
    expect(JSON.parse(window.localStorage.getItem(STORE_KEY) as string)).toEqual({ scope: "custom", customPorts: "9443" })
  })

  it("ignores a malformed remembered value", () => {
    window.localStorage.setItem(STORE_KEY, "{not json")
    renderAt("/scan/new")
    expect(screen.getByRole("radio", { name: /top 1000/i })).toBeChecked()
    expect(screen.queryByText(RESTORED)).toBeNull()
    cleanupStore("unknown")
  })

  it("a clone pre-fill beats the remembered scope and hides the restored message", async () => {
    window.localStorage.setItem(STORE_KEY, JSON.stringify({ scope: "all", customPorts: "" }))
    server.use(
      http.get("*/api/jobs/abc/config", () =>
        HttpResponse.json({
          config: {}, notices: { credentials_omitted: false, uploaded_spec_omitted: false },
          form: { targets: "10.0.0.1", profile: "standard", calibration: "balanced", enable_nmap: false, port_scope: "common" },
        }),
      ),
    )
    renderAt("/scan/new?clone=abc&target=x")
    await waitFor(() => expect(screen.getByRole("radio", { name: /common tls/i })).toBeChecked())
    expect(screen.queryByText(RESTORED)).toBeNull()
  })

  it("works when localStorage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied") })
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("denied") })
    server.use(http.post("*/api/jobs", () => HttpResponse.json({ job_id: "j1", status: "queued" }, { status: 201 })))
    renderAt("/scan/new")
    expect(screen.getByRole("radio", { name: /top 1000/i })).toBeChecked()
    submitForm()
    await waitFor(() => expect(screen.getByRole("button", { name: /^run scan$/i })).toBeEnabled())
    expect(screen.queryByText(/denied/)).toBeNull()
  })
})

function cleanupStore(scope: string) {
  window.localStorage.setItem(STORE_KEY, JSON.stringify({ scope, customPorts: "1" }))
  const { unmount } = renderAt("/scan/new")
  expect(screen.getAllByRole("radio", { name: /top 1000/i })[0]).toBeChecked()
  expect(screen.queryByText(RESTORED)).toBeNull()
  unmount()
}
