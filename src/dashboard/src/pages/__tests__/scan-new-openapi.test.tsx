/**
 * Phase 250 Plan 12 (PARITY-10; D-04, A-07): OpenAPI Spec upload / URL on New Scan.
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

function renderPage() {
  return render(
    <MemoryRouter>
      <ScanNewPage />
    </MemoryRouter>,
  )
}

function captureJobs(status = 200, responseBody: Record<string, unknown> = { job_id: "j1", status: "queued" }) {
  const captured: { body: Record<string, unknown> | null; count: number } = { body: null, count: 0 }
  server.use(
    http.post("*/api/jobs", async ({ request }) => {
      captured.count += 1
      captured.body = (await request.json()) as Record<string, unknown>
      return HttpResponse.json(responseBody, { status })
    }),
  )
  return captured
}

function openAdvanced() {
  fireEvent.click(screen.getByRole("button", { name: /^advanced$/i }))
}

function chooseMode(label: RegExp) {
  fireEvent.click(screen.getByRole("radio", { name: label }))
}

function pickFile(file: File) {
  const input = document.getElementById("openapi-spec-file") as HTMLInputElement
  fireEvent.change(input, { target: { files: [file] } })
}

function submit() {
  fireEvent.change(screen.getByLabelText("Targets"), { target: { value: "192.168.1.5" } })
  fireEvent.click(screen.getByRole("button", { name: /run scan/i }))
}

describe("ScanNewPage - OpenAPI Spec (PARITY-10)", () => {
  it("defaults to No spec and sends no OpenAPI keys", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    expect(screen.getByRole("radio", { name: /no spec/i })).toBeChecked()
    submit()
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body).not.toHaveProperty("openapi_spec_upload")
    expect(captured.body).not.toHaveProperty("openapi_spec_url")
  })

  it("sends an uploaded spec as base64 JSON on Run Scan", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    const text = '{"openapi":"3.0.0","info":{"title":"t","version":"1"},"paths":{}}'
    pickFile(new File([text], "spec.json", { type: "application/json" }))
    expect(captured.count).toBe(0)
    submit()
    await waitFor(() => expect(captured.body).not.toBeNull())
    const upload = captured.body?.openapi_spec_upload as { filename: string; content_b64: string }
    expect(upload.filename).toBe("spec.json")
    expect(atob(upload.content_b64)).toBe(text)
    expect(captured.body).not.toHaveProperty("openapi_spec_url")
  })

  it("blocks a file over 5 MB", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    pickFile(new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.json"))
    expect(screen.getByText("This file is larger than 5 MB. Choose a smaller spec.")).toBeInTheDocument()
    submit()
    await new Promise((r) => setTimeout(r, 50))
    expect(captured.count).toBe(0)
  })

  it("blocks a wrong file type", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    pickFile(new File(["x"], "spec.txt"))
    expect(screen.getByText("Choose a .json, .yaml or .yml file.")).toBeInTheDocument()
    submit()
    await new Promise((r) => setTimeout(r, 50))
    expect(captured.count).toBe(0)
  })

  it("sends a URL and shows the server 422 under the URL field", async () => {
    const captured = captureJobs(422, {
      detail: [{ loc: ["body", "openapi_spec_url"], msg: "The spec URL host is not one of the scan targets.", type: "value_error" }],
    })
    renderPage()
    openAdvanced()
    chooseMode(/use a url/i)
    fireEvent.change(document.getElementById("openapi-spec-url") as HTMLElement, {
      target: { value: "https://evil.example/openapi.json" },
    })
    submit()
    await waitFor(() =>
      expect(screen.getByText("The spec URL host is not one of the scan targets.")).toBeInTheDocument(),
    )
    expect(captured.body?.openapi_spec_url).toBe("https://evil.example/openapi.json")
    const url = document.getElementById("openapi-spec-url") as HTMLElement
    expect(url.parentElement).toContainElement(screen.getByText("The spec URL host is not one of the scan targets."))
  })

  it("clears the file and URL when No spec is chosen again", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    chooseMode(/use a url/i)
    fireEvent.change(document.getElementById("openapi-spec-url") as HTMLElement, {
      target: { value: "https://api.example.com/openapi.json" },
    })
    chooseMode(/no spec/i)
    chooseMode(/use a url/i)
    expect((document.getElementById("openapi-spec-url") as HTMLInputElement).value).toBe("")
    chooseMode(/no spec/i)
    submit()
    await waitFor(() => expect(captured.body).not.toBeNull())
    expect(captured.body).not.toHaveProperty("openapi_spec_url")
  })

  it("shows a Set badge on the OpenAPI Spec heading when a file or URL is set", () => {
    renderPage()
    openAdvanced()
    const heading = screen.getByText("OpenAPI Spec")
    expect(heading.textContent).not.toMatch(/Set/)
    chooseMode(/use a url/i)
    fireEvent.change(document.getElementById("openapi-spec-url") as HTMLElement, {
      target: { value: "https://api.example.com/openapi.json" },
    })
    expect(screen.getByText("OpenAPI Spec").textContent).toMatch(/Set/)
  })
  it("UI-1: a rejected spec file with Advanced collapsed re-opens the panel, shows the error and focuses the control", async () => {
    const captured = captureJobs()
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    pickFile(new File(["x"], "spec.txt"))
    // collapse Advanced again so the message is unmounted
    fireEvent.click(screen.getByRole("button", { name: /^advanced$/i }))
    await waitFor(() => expect(screen.queryByText("Choose a .json, .yaml or .yml file.")).toBeNull())
    submit()
    expect(await screen.findByText("Choose a .json, .yaml or .yml file.")).toBeInTheDocument()
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Remove File" })),
    )
    expect(captured.count).toBe(0)
  })

  it("UI-1: the hidden file input is not a tab stop", () => {
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    expect(document.getElementById("openapi-spec-file")?.getAttribute("tabindex")).toBe("-1")
  })

  it("UI-1: the OpenAPI radio group has an accessible name", () => {
    renderPage()
    openAdvanced()
    expect(screen.getByRole("radiogroup", { name: /openapi spec/i })).toBeInTheDocument()
  })

  it("UI-1: a server rejection of an uploaded spec renders in the destructive token", async () => {
    captureJobs(422, {
      detail: [{ loc: ["body", "openapi_spec_upload"], msg: "The spec could not be parsed.", type: "value_error" }],
    })
    renderPage()
    openAdvanced()
    chooseMode(/upload a file/i)
    pickFile(new File(["{}"], "ok.json"))
    submit()
    const msg = await screen.findByText(/spec could not be parsed/i)
    expect(msg.className).toContain("text-destructive")
  })
})
