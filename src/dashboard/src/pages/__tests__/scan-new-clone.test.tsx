/**
 * Phase 250 Plan 13 (PARITY-12; D-09, D-10): Clone pre-fills the whole scan
 * configuration from GET /api/jobs/{id}/config on New Scan.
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
  http.get("*/api/connectors/availability", () => HttpResponse.json({ connectors: [] })),
)
beforeAll(() => server.listen({ onUnhandledRequest: "bypass" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

import { ScanNewPage } from "@/pages/scan-new"

const FORM = {
  targets: "10.0.0.0/24",
  profile: "deep",
  calibration: "strict",
  enable_nmap: false,
  port_scope: "custom",
  custom_ports: "443,8443",
  connectors: { enable_vault: true },
  advanced: { tls_enum_mode: "deep", data_classification: "regulated" },
  include_ips: ["10.0.5.20"],
  exclude_ips: ["10.0.5.0/30"],
  assessment: { name: "Q4 review", crown_jewels: ["payments"] },
  openapi_spec_url: "https://example.test/openapi.json",
}

function configResponse(form: Record<string, unknown> = FORM, notices: Record<string, boolean> = {}) {
  return HttpResponse.json({
    config: {},
    form,
    notices: { credentials_omitted: false, uploaded_spec_omitted: false, ...notices },
  })
}

function renderClone(url = "/scan/new?clone=abc&target=1.2.3.4&profile=quick&calibration=lenient") {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <ScanNewPage />
    </MemoryRouter>,
  )
}

describe("ScanNewPage - clone pre-fill (PARITY-12)", () => {
  it("disables the form while the clone loads", async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => { release = r })
    server.use(http.get("*/api/jobs/abc/config", async () => { await gate; return configResponse() }))
    renderClone()
    const run = screen.getByRole("button", { name: /loading scan configuration/i })
    expect(run).toBeDisabled()
    expect(screen.getByLabelText("Targets")).toBeDisabled()
    release()
    await waitFor(() => expect(screen.getByRole("button", { name: /^run scan$/i })).toBeEnabled())
  })

  it("pre-fills the full configuration from a clone", async () => {
    server.use(http.get("*/api/jobs/abc/config", () => configResponse()))
    renderClone()
    await waitFor(() => expect(screen.getByLabelText("Targets")).toHaveValue("10.0.0.0/24"))
    expect(screen.getByRole("radio", { name: /deep/i })).toBeChecked()
    expect(screen.getByRole("radio", { name: /strict/i })).toBeChecked()
    expect(screen.getByRole("radio", { name: /custom/i })).toBeChecked()
    expect(document.getElementById("custom_ports")).toHaveValue("443,8443")
    expect(document.getElementById("include_ips")).toHaveValue("10.0.5.20")
    expect(document.getElementById("exclude_ips")).toHaveValue("10.0.5.0/30")
    // Advanced and Report details opened automatically (their inputs are mounted).
    expect(document.getElementById("assessment_name")).toHaveValue("Q4 review")
    expect(document.getElementById("assessment_crown_jewels")).toHaveValue("payments")
    expect(document.getElementById("advanced-ports-tls")).not.toBeNull()
    expect(screen.getByRole("radio", { name: /use a url/i })).toBeChecked()
    expect(document.getElementById("openapi-spec-url")).toHaveValue("https://example.test/openapi.json")
    expect(screen.getByRole("button", { name: /^connectors/i })).toHaveAttribute("aria-expanded", "true")
  })

  it("shows the credentials notice and leaves credential inputs empty", async () => {
    server.use(http.get("*/api/jobs/abc/config", () => configResponse(FORM, { credentials_omitted: true })))
    renderClone()
    expect(await screen.findByText("Cloned from a previous scan")).toBeInTheDocument()
    expect(screen.getByText(/Credentials are not copied/)).toBeInTheDocument()
    expect(screen.queryByText(/uploaded OpenAPI spec is not copied/i)).toBeNull()
    document.querySelectorAll<HTMLInputElement>('input[id^="cred-"]').forEach((i) => expect(i.value).toBe(""))
  })

  it("adds the uploaded-spec line when the source used an uploaded spec", async () => {
    const { openapi_spec_url: _u, ...rest } = FORM
    void _u
    server.use(http.get("*/api/jobs/abc/config", () => configResponse(rest, { uploaded_spec_omitted: true })))
    renderClone()
    expect(await screen.findByText(/The uploaded OpenAPI spec is not copied\./)).toBeInTheDocument()
    expect(screen.getByRole("radio", { name: /no spec/i })).toBeChecked()
  })

  it("falls back with the amber notice when the config is not available", async () => {
    server.use(http.get("*/api/jobs/abc/config", () => HttpResponse.json({ detail: "x" }, { status: 404 })))
    renderClone()
    expect(await screen.findByText("Scan configuration not available")).toBeInTheDocument()
    expect(screen.getByLabelText("Targets")).toHaveValue("1.2.3.4")
    expect(screen.getByRole("radio", { name: /quick/i })).toBeChecked()
    expect(screen.getByRole("radio", { name: /lenient/i })).toBeChecked()
    expect(screen.getByRole("button", { name: /^run scan$/i })).toBeEnabled()
  })

  it("keeps the reconstructed notice for sessions without a profile", async () => {
    renderClone("/scan/new?target=1.2.3.4&reconstructed=1")
    expect(screen.getByText("Targets reconstructed from scan results")).toBeInTheDocument()
    expect(screen.queryByText("Cloned from a previous scan")).toBeNull()
    expect(screen.queryByText("Scan configuration not available")).toBeNull()
  })

  it("a pre-filled form submits the same configuration", async () => {
    server.use(http.get("*/api/jobs/abc/config", () => configResponse()))
    let body: Record<string, unknown> | null = null
    server.use(
      http.post("*/api/jobs", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({ job_id: "j2", status: "queued" })
      }),
    )
    renderClone()
    await waitFor(() => expect(screen.getByLabelText("Targets")).toHaveValue("10.0.0.0/24"))
    fireEvent.click(screen.getByRole("button", { name: /^run scan$/i }))
    await waitFor(() => expect(body).not.toBeNull())
    const b = body as unknown as Record<string, unknown>
    expect(b).toMatchObject({
      targets: "10.0.0.0/24", profile: "deep", calibration: "strict",
      port_scope: "custom", custom_ports: "443,8443",
      include_ips: ["10.0.5.20"], exclude_ips: ["10.0.5.0/30"],
      assessment: { name: "Q4 review", crown_jewels: ["payments"] },
      openapi_spec_url: "https://example.test/openapi.json",
    })
    expect(b.connectors).toEqual({ enable_vault: true })
    expect(b.advanced).toMatchObject({ tls_enum_mode: "deep", data_classification: "regulated" })
    expect(b).not.toHaveProperty("credentials")
  })
})
