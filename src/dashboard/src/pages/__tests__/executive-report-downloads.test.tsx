import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/react"

// Phase 209 Plan 02 (DELIV-02) — Wave 0 RED scaffolding for the Executive-page
// download control. The component under test (`ExecutivePage`'s five-format
// download group) does NOT exist yet — it lands in plan 209-04. Every leg in
// this file is expected to FAIL until then. Do not weaken these assertions to
// make them pass early; do not build the UI here to satisfy them.
//
// Copy strings asserted below are VERBATIM from 209-UI-SPEC.md's Copywriting
// Contract (locked, approved 6/6) — a paraphrase here would silently diverge
// from what plan 209-04 is required to render.

// SCORE-04 / D-09/D-10 (184.4): mutable so tests can drive the capped vs.
// uncapped scenario; undefined (default) documents the uncapped case. Copied
// verbatim from the executive-pdf-cleanup.test.tsx mock shape (209-PATTERNS.md).
let scanDataRatingCapReason: string | undefined = undefined

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => ({
    data: {
      meta: { scan_id: "1", scanned_at: "2026-05-15T00:00:00Z", total_endpoints: 0, total_findings: 0 },
      score: {
        score: 50, rating: "Moderate", rating_cap_reason: scanDataRatingCapReason,
        subscores: { hygiene: 0, modern_tls: 0, identity_trust: 0, agility_signals: 0, data_at_rest: 0, data_in_motion: 0 },
        drivers: [],
      },
      confidence: { confidence_score: 0, confidence_rating: "LOW", factor_breakdown: {} },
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

const revokeSpy = vi.fn()
const createSpy = vi.fn(() => "blob:fake-url")

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

// --- Manifest fixture shape (209-UI-SPEC.md § Interaction Contract) ---------

type FormatKey = "html" | "pdf" | "docx" | "cbom-json" | "cbom-xml"

interface ManifestFormatEntry {
  available: boolean
  reason: string | null
}

interface Manifest {
  scan_time: string | null
  stamp: string
  formats: Record<FormatKey, ManifestFormatEntry>
}

function makeManifest(
  overrides: {
    scan_time?: string | null
    formats?: Partial<Record<FormatKey, ManifestFormatEntry>>
  } = {}
): Manifest {
  const defaults: Record<FormatKey, ManifestFormatEntry> = {
    html: { available: true, reason: null },
    pdf: { available: true, reason: null },
    docx: { available: true, reason: null },
    "cbom-json": { available: true, reason: null },
    "cbom-xml": { available: true, reason: null },
  }
  return {
    scan_time: Object.prototype.hasOwnProperty.call(overrides, "scan_time")
      ? overrides.scan_time ?? null
      : "2026-09-14T09:12:00Z",
    stamp: "20260914T091200Z",
    formats: { ...defaults, ...(overrides.formats ?? {}) },
  }
}

type DownloadResult = {
  ok: boolean
  status?: number
  json?: () => Promise<unknown>
  blob?: () => Promise<Blob>
}

// Module-level mutable state each test configures before rendering.
let manifest: Manifest
let downloadImpl: (fmt: string) => Promise<DownloadResult>

function defaultDownloadImpl(): Promise<DownloadResult> {
  return Promise.resolve({
    ok: true,
    blob: async () => new Blob(["fake-artifact-bytes"], { type: "application/octet-stream" }),
  })
}

// Installs the URL-branching fetchApi mock: manifest GET, per-format download
// GET, and a benign default for the pre-existing /api/export/pdf POST so the
// existing Export PDF button does not throw while these tests render the page.
function installFetchApiMock() {
  fetchApiMock.mockImplementation((url: unknown) => {
    if (typeof url === "string" && url === "/api/reports/latest/manifest") {
      return Promise.resolve({ ok: true, json: async () => manifest })
    }
    if (typeof url === "string" && url.startsWith("/api/export/pdf")) {
      return Promise.resolve({
        ok: true,
        blob: async () => new Blob(["%PDF-1.4"], { type: "application/pdf" }),
      })
    }
    const m = typeof url === "string" ? url.match(/^\/api\/reports\/latest\/([a-z0-9-]+)$/) : null
    if (m) {
      return downloadImpl(m[1])
    }
    return Promise.resolve({ ok: true, json: async () => ({}) })
  })
}

// Reason text is contractually "reachable in the DOM (as tooltip content,
// title, or aria-describedby target)" per the UI-SPEC — plan 209-04 keeps the
// tooltip-shape freedom, so this assertion checks multiple plausible surfaces
// rather than one hardcoded implementation detail.
function expectReasonReachable(reason: string) {
  const byText = screen.queryByText(reason)
  const byTitle = document.querySelector(`[title="${reason}"]`)
  const byAriaLabel = document.querySelector(`[aria-label="${reason}"]`)
  const byAriaDescription = Array.from(document.querySelectorAll("[aria-describedby]")).find((el) => {
    const id = el.getAttribute("aria-describedby")
    const described = id ? document.getElementById(id) : null
    return described?.textContent === reason
  })
  expect(byText || byTitle || byAriaLabel || byAriaDescription).toBeTruthy()
}

beforeEach(() => {
  fetchApiMock.mockReset()
  revokeSpy.mockReset()
  createSpy.mockClear()
  createSpy.mockImplementation(() => "blob:fake-url")
  scanDataRatingCapReason = undefined
  manifest = makeManifest()
  downloadImpl = defaultDownloadImpl
  // vitest 4 constructs URL internally; keep it constructible (D-05, Pitfall 12)
  vi.stubGlobal("URL", Object.assign(
    class extends URL {},
    { createObjectURL: createSpy, revokeObjectURL: revokeSpy },
  ))
  vi.stubGlobal("ResizeObserver", ResizeObserverStub)
  vi.useFakeTimers({ shouldAdvanceTime: true })
  installFetchApiMock()
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

// ---------------------------------------------------------------------------
// Task 1: render / availability legs
// ---------------------------------------------------------------------------

describe("ExecutivePage — DELIV-02 report download group (render/availability)", () => {
  it("renders all five download buttons with the locked labels", async () => {
    // The module under test MUST be imported dynamically, AFTER vi.mock
    // registration — a static top-level import would bind the real fetchApi
    // and every branch above would silently no-op (209-PATTERNS.md).
    const { ExecutivePage } = await import("@/pages/executive")
    const { container } = render(<ExecutivePage />)

    await waitFor(() => expect(fetchApiMock).toHaveBeenCalled())

    const labels = ["HTML", "PDF", "DOCX", "CBOM (JSON)", "CBOM (XML)"]
    for (const label of labels) {
      const button = await screen.findByRole("button", { name: label })
      expect(button).toBeEnabled()
    }

    const group = container.querySelector('[aria-label="Download report artifacts"]')
    expect(group).not.toBeNull()
  })

  it("shows the scan-time disclosure when the manifest reports a scan_time", async () => {
    manifest = makeManifest({ scan_time: "2026-09-14T09:12:00Z" })
    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const disclosure = await screen.findByText(/^Report from scan: /)
    expect(disclosure.textContent).toMatch(/^Report from scan: /)
  })

  it("shows the explicit-unknown scan-time copy when scan_time is null", async () => {
    manifest = makeManifest({ scan_time: null })
    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const unknownLine = await screen.findByText("Report artifacts found — scan time unknown")
    // D-01/D-03: never substitute render time or today's date for a genuinely
    // unknown scan time — the line must carry no digits at all.
    expect(unknownLine.textContent).not.toMatch(/\d/)
    expect(screen.queryByText(/^Report from scan: /)).not.toBeInTheDocument()
  })

  it("renders an unavailable format disabled with its verbatim reason", async () => {
    const reason = "DOCX requires the optional extra: pip install 'quirk-scanner[docx]'"
    manifest = makeManifest({ formats: { docx: { available: false, reason } } })
    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const docxButton = await screen.findByRole("button", { name: "DOCX" })
    expect(docxButton).toBeDisabled()

    for (const label of ["HTML", "PDF", "CBOM (JSON)", "CBOM (XML)"]) {
      const button = await screen.findByRole("button", { name: label })
      expect(button).toBeEnabled()
    }

    expectReasonReachable(reason)
    // D-09: never collapse the specific reason into a generic "unavailable".
    expect(screen.queryByText(/^unavailable$/i)).not.toBeInTheDocument()
  })

  it("renders the fresh-install copy when every format is unavailable", async () => {
    const noScanReason = "No scan has run yet."
    manifest = makeManifest({
      scan_time: null,
      formats: {
        html: { available: false, reason: noScanReason },
        pdf: { available: false, reason: noScanReason },
        docx: { available: false, reason: noScanReason },
        "cbom-json": { available: false, reason: noScanReason },
        "cbom-xml": { available: false, reason: noScanReason },
      },
    })
    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    await screen.findByText("No report artifacts yet — run a scan first.")

    // D-10: every button still renders, disabled — not removed. An empty
    // control is exactly what D-10 forbids.
    for (const label of ["HTML", "PDF", "DOCX", "CBOM (JSON)", "CBOM (XML)"]) {
      const button = await screen.findByRole("button", { name: label })
      expect(button).toBeDisabled()
    }

    expect(screen.queryByText(/no report exists/i)).not.toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Task 2: download-interaction legs (per-format loading, failure trap, blob
// cleanup)
// ---------------------------------------------------------------------------

describe("ExecutivePage — DELIV-02 report download group (interaction state machine)", () => {
  it("clicking a format downloads it through fetchApi and creates exactly one object URL", async () => {
    const originalCreateElement = document.createElement.bind(document)
    const createdAnchors: HTMLAnchorElement[] = []
    const createElementSpy = vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const el = originalCreateElement(tag)
      if (tag === "a") createdAnchors.push(el as HTMLAnchorElement)
      return el
    })
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})

    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const pdfButton = await screen.findByRole("button", { name: "PDF" })
    fireEvent.click(pdfButton)

    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1))

    const downloadCall = fetchApiMock.mock.calls.find(
      ([url]) => typeof url === "string" && url.includes("/api/reports/latest/pdf")
    )
    expect(downloadCall).toBeTruthy()
    const [, opts] = downloadCall as [string, { method?: string } | undefined]
    // Read-only download route: never a POST.
    expect(opts?.method).not.toBe("POST")

    expect(clickSpy).toHaveBeenCalledTimes(1)
    expect(createdAnchors[createdAnchors.length - 1]?.download).toBeTruthy()

    vi.advanceTimersByTime(500)
    expect(revokeSpy).toHaveBeenCalledWith("blob:fake-url")

    createElementSpy.mockRestore()
    clickSpy.mockRestore()
  })

  it("only the clicked format enters the loading state", async () => {
    // Boxed in an object (rather than a bare `let`) to sidestep a TS control-flow
    // narrowing quirk where a `let` reassigned only inside a Promise executor
    // narrows to `never` at the later read site.
    const docxResolver: { fn: ((v: DownloadResult) => void) | null } = { fn: null }
    downloadImpl = (fmt: string) => {
      if (fmt === "docx") {
        return new Promise<DownloadResult>((resolve) => {
          docxResolver.fn = resolve
        })
      }
      return defaultDownloadImpl()
    }

    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const docxButton = await screen.findByRole("button", { name: "DOCX" })
    fireEvent.click(docxButton)

    // Only DOCX enters loading; a single global "downloading" boolean would
    // fail this assertion by disabling every button.
    await waitFor(() => expect(screen.getByRole("button", { name: /Preparing…/ })).toBeInTheDocument())

    for (const label of ["HTML", "PDF", "CBOM (JSON)", "CBOM (XML)"]) {
      const button = screen.getByRole("button", { name: label })
      expect(button).toBeEnabled()
    }

    // Resolve the hung promise so the test does not leave an unhandled
    // pending state behind for later tests.
    docxResolver.fn?.({ ok: true, blob: async () => new Blob(["x"]) })
    await waitFor(() => expect(screen.queryByRole("button", { name: /Preparing…/ })).not.toBeInTheDocument())
  })

  it("a non-200 download never creates an object URL and surfaces the failure copy", async () => {
    downloadImpl = (fmt: string) => {
      if (fmt === "pdf") {
        return Promise.resolve({ ok: false, status: 500, json: async () => ({ detail: "boom" }) })
      }
      return defaultDownloadImpl()
    }

    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const pdfButton = await screen.findByRole("button", { name: "PDF" })
    fireEvent.click(pdfButton)

    await screen.findByText(/Download failed:/)

    // This is the executable form of the D-07 trap: a JSON error body must
    // never be treated as a downloadable blob.
    expect(createSpy).not.toHaveBeenCalled()
    expect(screen.getByText(/Download failed:/).textContent).toContain("boom")
  })

  it("falls back to the generic failure copy when the error body cannot be parsed", async () => {
    downloadImpl = (fmt: string) => {
      if (fmt === "pdf") {
        return Promise.resolve({
          ok: false,
          status: 502,
          json: async () => {
            throw new Error("not json")
          },
        })
      }
      return defaultDownloadImpl()
    }

    const { ExecutivePage } = await import("@/pages/executive")
    render(<ExecutivePage />)

    const pdfButton = await screen.findByRole("button", { name: "PDF" })
    fireEvent.click(pdfButton)

    await screen.findByText("Could not reach the report file. Try again.")
    expect(createSpy).not.toHaveBeenCalled()
  })

  it("concurrent downloads each revoke their own blob URL on unmount", async () => {
    let counter = 0
    createSpy.mockImplementation(() => `blob:fake-${counter++}`)

    const { ExecutivePage } = await import("@/pages/executive")
    const { unmount } = render(<ExecutivePage />)

    const htmlButton = await screen.findByRole("button", { name: "HTML" })
    const pdfButton = await screen.findByRole("button", { name: "PDF" })

    fireEvent.click(htmlButton)
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1))

    fireEvent.click(pdfButton)
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(2))

    // The existing single-ref-pair pattern in executive.tsx cannot satisfy
    // this leg — it only tracks one blob URL / timer pair at a time. This is
    // the leg that forces plan 04 to generalize that discipline to a
    // per-format map.
    unmount()

    expect(revokeSpy).toHaveBeenCalledWith("blob:fake-0")
    expect(revokeSpy).toHaveBeenCalledWith("blob:fake-1")
  })
})

// ---------------------------------------------------------------------------
// Phase 251 Plan 07 (RPT-06/RPT-07): the group follows the selected scan
// ---------------------------------------------------------------------------

const ISO_ID = "2026-12-05T18:36:03.339699+00:00"
const ISO_ID_ENCODED = "2026-12-05T18%3A36%3A03.339699%2B00%3A00"
const LEGACY_ID = "2026-05-14 11:51:54"

function allUnavailable(reason: string): Manifest {
  const entry = { available: false, reason }
  return makeManifest({
    scan_time: null,
    formats: { html: entry, pdf: entry, docx: entry, "cbom-json": entry, "cbom-xml": entry },
  })
}

async function renderForScan(id: string | null) {
  const { ScanContext } = await import("@/context/ScanContext")
  const { ExecutivePage } = await import("@/pages/executive")
  const Wrap = ({ scanId }: { scanId: string | null }) => (
    <ScanContext.Provider value={{ selectedScanId: scanId, setSelectedScanId: () => {} }}>
      <ExecutivePage />
    </ScanContext.Provider>
  )
  const result = render(<Wrap scanId={id} />)
  return { ...result, Wrap }
}

function manifestUrls(): string[] {
  return fetchApiMock.mock.calls
    .map(([u]) => u as string)
    .filter((u) => typeof u === "string" && u.endsWith("/manifest"))
}

describe("ExecutivePage — 251-07 per-scan report downloads", () => {
  it("fetches the per-scan manifest with the encoded scan id", async () => {
    fetchApiMock.mockImplementation((url: unknown) => {
      if (url === `/api/scans/${ISO_ID_ENCODED}/reports/manifest`) {
        return Promise.resolve({ ok: true, json: async () => manifest })
      }
      return Promise.resolve({ ok: true, json: async () => ({}) })
    })
    await renderForScan(ISO_ID)
    await screen.findByRole("button", { name: "HTML" })
    expect(manifestUrls()).toEqual([`/api/scans/${ISO_ID_ENCODED}/reports/manifest`])
    expect(manifestUrls()[0]).not.toContain("+")
  })

  it("encodes a legacy space-separated scan id", async () => {
    await renderForScan(LEGACY_ID)
    await waitFor(() => expect(manifestUrls().length).toBeGreaterThan(0))
    expect(manifestUrls()[0]).toBe("/api/scans/2026-05-14%2011%3A51%3A54/reports/manifest")
  })

  it("downloads from the per-scan route and names the file with the stamp", async () => {
    const originalCreateElement = document.createElement.bind(document)
    const anchors: HTMLAnchorElement[] = []
    const spy = vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const el = originalCreateElement(tag)
      if (tag === "a") anchors.push(el as HTMLAnchorElement)
      return el
    })
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
    fetchApiMock.mockImplementation((url: unknown) => {
      if (typeof url === "string" && url.endsWith("/manifest")) {
        return Promise.resolve({ ok: true, json: async () => manifest })
      }
      return defaultDownloadImpl()
    })
    await renderForScan(ISO_ID)
    fireEvent.click(await screen.findByRole("button", { name: "CBOM (JSON)" }))
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1))
    expect(fetchApiMock).toHaveBeenCalledWith(`/api/scans/${ISO_ID_ENCODED}/reports/cbom-json`)
    expect(anchors[anchors.length - 1].download).toBe("quirk-report-20260914T091200Z.cdx.json")
    spy.mockRestore()
    clickSpy.mockRestore()
  })

  it("refetches on a scan change and ignores a stale response for the previous id", async () => {
    const slowA: { fn: ((v: unknown) => void) | null } = { fn: null }
    const manifestB = makeManifest({ scan_time: "2026-11-01T00:00:00Z" })
    const manifestA = makeManifest({ scan_time: "2020-01-01T00:00:00Z" })
    fetchApiMock.mockImplementation((url: unknown) => {
      if (typeof url === "string" && url.includes("A-scan")) {
        return new Promise((resolve) => {
          slowA.fn = () => resolve({ ok: true, json: async () => manifestA })
        })
      }
      if (typeof url === "string" && url.includes("B-scan")) {
        return Promise.resolve({ ok: true, json: async () => manifestB })
      }
      return Promise.resolve({ ok: true, json: async () => ({}) })
    })
    const { rerender, Wrap } = await renderForScan("A-scan")
    await waitFor(() => expect(slowA.fn).not.toBeNull())
    rerender(<Wrap scanId="B-scan" />)
    await screen.findByText(/^Report from scan: /)
    const shown = screen.getByText(/^Report from scan: /).textContent
    slowA.fn?.(undefined)
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.getByText(/^Report from scan: /).textContent).toBe(shown)
    expect(shown).not.toContain("2020")
    expect(manifestUrls()).toEqual([
      "/api/scans/A-scan/reports/manifest",
      "/api/scans/B-scan/reports/manifest",
    ])
  })

  it("shows the loading status with no buttons while the manifest is in flight", async () => {
    fetchApiMock.mockImplementation(() => new Promise(() => {}))
    await renderForScan(ISO_ID)
    const status = await screen.findByRole("status")
    expect(status.textContent).toBe("Checking reports for this scan...")
    expect(screen.queryByRole("button", { name: "HTML" })).not.toBeInTheDocument()
  })

  it("uses the no-selection loading copy and the latest manifest URL", async () => {
    fetchApiMock.mockImplementation(() => new Promise(() => {}))
    await renderForScan(null)
    const status = await screen.findByRole("status")
    expect(status.textContent).toBe("Checking for reports...")
    expect(manifestUrls()).toEqual(["/api/reports/latest/manifest"])
  })

  it("says the selected scan has no report files when every format is unavailable", async () => {
    manifest = allUnavailable("No report files were found for this scan on the server.")
    fetchApiMock.mockImplementation(() => Promise.resolve({ ok: true, json: async () => manifest }))
    await renderForScan(ISO_ID)
    await screen.findByText("No report files for this scan. Select another scan or run a new one.")
    expect(screen.getByRole("button", { name: "HTML" })).toBeDisabled()
    expect(screen.queryByText("No report artifacts yet — run a scan first.")).not.toBeInTheDocument()
  })

  it("treats a 404 manifest for the selected scan as no report files", async () => {
    fetchApiMock.mockImplementation(() =>
      Promise.resolve({ ok: false, status: 404, json: async () => ({ detail: "nope" }) }),
    )
    await renderForScan(ISO_ID)
    await screen.findByText("No report files for this scan. Select another scan or run a new one.")
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  })

  it("shows a destructive alert and disabled buttons when the manifest fetch fails with a 500", async () => {
    fetchApiMock.mockImplementation(() =>
      Promise.resolve({ ok: false, status: 500, json: async () => ({ detail: "boom" }) }),
    )
    await renderForScan(ISO_ID)
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe("The report list could not be loaded. Select Reload Report List to try again.")
    expect(alert.className).toContain("text-destructive")
    expect(screen.getByRole("button", { name: "HTML" })).toBeDisabled()
    expect(document.querySelector('[title="The report list could not be loaded."]')).not.toBeNull()
    expect(screen.queryByText("No report artifacts yet — run a scan first.")).not.toBeInTheDocument()
  })

  it("shows the fetch-failed alert on a network error rather than the no-scan copy", async () => {
    fetchApiMock.mockImplementation(() => Promise.reject(new Error("network")))
    await renderForScan(null)
    await screen.findByText("The report list could not be loaded. Select Reload Report List to try again.")
    expect(screen.queryByText("No report artifacts yet — run a scan first.")).not.toBeInTheDocument()
  })

  it("renders a per-scan download 404 as a destructive alert", async () => {
    fetchApiMock.mockImplementation((url: unknown) => {
      if (typeof url === "string" && url.endsWith("/manifest")) {
        return Promise.resolve({ ok: true, json: async () => manifest })
      }
      return Promise.resolve({ ok: false, status: 404, json: async () => ({ detail: "report file not found" }) })
    })
    await renderForScan(ISO_ID)
    fireEvent.click(await screen.findByRole("button", { name: "PDF" }))
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe("Download failed: report file not found")
    expect(alert.className).toContain("text-destructive")
    expect(createSpy).not.toHaveBeenCalled()
  })

  it("moves focus to the loading status when a focused download button unmounts on a scan change", async () => {
    const slowB: { fn: (() => void) | null } = { fn: null }
    fetchApiMock.mockImplementation((url: unknown) => {
      if (typeof url === "string" && url.includes("B-scan")) {
        return new Promise((resolve) => {
          slowB.fn = () => resolve({ ok: true, json: async () => manifest })
        })
      }
      return Promise.resolve({ ok: true, json: async () => manifest })
    })
    const { rerender, Wrap } = await renderForScan("A-scan")
    const button = await screen.findByRole("button", { name: "HTML" })
    button.focus()
    expect(document.activeElement).toBe(button)
    rerender(<Wrap scanId="B-scan" />)
    const status = await screen.findByRole("status")
    await waitFor(() => expect(document.activeElement).toBe(status))
    expect(status.getAttribute("tabindex")).toBe("-1")
    slowB.fn?.()
    await screen.findByRole("button", { name: "HTML" })
  })

  // 251 review IN-05: the fetch-failed state offers an in-place retry, like
  // ReportsDialog's Reload Report List, instead of "reload the page".
  it("retries the manifest in place from the fetch-failed alert", async () => {
    let calls = 0
    const pending: { fn: (() => void) | null } = { fn: null }
    fetchApiMock.mockImplementation((url: unknown) => {
      if (typeof url === "string" && url.endsWith("/manifest")) {
        calls += 1
        if (calls === 1) return Promise.resolve({ ok: false, status: 500, json: async () => ({}) })
        return new Promise((resolve) => {
          pending.fn = () => resolve({ ok: true, json: async () => manifest })
        })
      }
      return Promise.resolve({ ok: true, json: async () => ({}) })
    })
    await renderForScan(ISO_ID)
    const retry = await screen.findByRole("button", { name: "Reload Report List" })
    expect(screen.getByRole("button", { name: "HTML" })).toBeDisabled()
    fireEvent.click(retry)
    const status = await screen.findByRole("status")
    await waitFor(() => expect(document.activeElement).toBe(status))
    expect(screen.queryByRole("button", { name: "Reload Report List" })).not.toBeInTheDocument()
    pending.fn?.()
    await waitFor(() => expect(screen.getByRole("button", { name: "HTML" })).toBeEnabled())
    expect(manifestUrls()).toHaveLength(2)
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    const caption = screen.getByText(/^Report from scan:/)
    await waitFor(() => expect(document.activeElement).toBe(caption))
  })

  it("returns focus to Reload Report List when the retry fails again", async () => {
    fetchApiMock.mockImplementation(() =>
      Promise.resolve({ ok: false, status: 500, json: async () => ({}) }),
    )
    await renderForScan(null)
    fireEvent.click(await screen.findByRole("button", { name: "Reload Report List" }))
    await waitFor(() => expect(manifestUrls()).toHaveLength(2))
    const again = await screen.findByRole("button", { name: "Reload Report List" })
    await waitFor(() => expect(document.activeElement).toBe(again))
    expect(screen.getByRole("alert").textContent).toBe(
      "The report list could not be loaded. Select Reload Report List to try again.",
    )
  })
})
