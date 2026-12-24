/**
 * Phase 268 D-11: the REAL useCompareData hook (only fetchApi is stubbed) must
 * route every malformed body to the page's existing error card, never throw.
 */
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { render, cleanup, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({
  fetchApi: (...args: unknown[]) => fetchApiMock(...args),
}))

const ERROR_COPY =
  "Could not load comparison. Both scans must exist and the server must be reachable."

const summary = (id: string) => ({
  scan_id: id,
  scanned_at: "2026-09-13T23:22:00Z",
  score: 50,
  subscores: {},
  rating: "FAIR",
})

function wellFormed() {
  return {
    scan_a: summary("a"),
    scan_b: summary("b"),
    score_delta: 0,
    subscore_deltas: {},
    added_findings: [],
    removed_findings: [],
    changed_endpoints: [],
    endpoints_only_in_a: [],
    endpoints_only_in_b: [],
    hardware_drift: [],
  }
}

function okResponse(json: () => Promise<unknown>) {
  return { ok: true, status: 200, statusText: "OK", headers: new Headers(), json }
}

async function renderCompare() {
  const { ComparePage } = await import("@/pages/compare")
  return render(
    <MemoryRouter initialEntries={["/compare?a=a&b=b"]}>
      <ComparePage />
    </MemoryRouter>,
  )
}

beforeEach(() => fetchApiMock.mockReset())
afterEach(() => cleanup())

describe("ComparePage malformed responses (D-11)", () => {
  it("shows the comparison error card for an empty object body", async () => {
    fetchApiMock.mockResolvedValue(okResponse(async () => ({})))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when a scan summary is missing its fields", async () => {
    fetchApiMock.mockResolvedValue(okResponse(async () => ({ scan_a: {} })))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card for an empty response body", async () => {
    fetchApiMock.mockResolvedValue(
      okResponse(async () => {
        throw new SyntaxError("Unexpected end of JSON input")
      }),
    )
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when the server returns a list as the error detail", async () => {
    fetchApiMock.mockResolvedValue({
      ok: false,
      status: 400,
      statusText: "Bad Request",
      headers: new Headers(),
      json: async () => ({ detail: [{ msg: "x" }] }),
    })
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when hardware_drift is missing (WR-02)", async () => {
    const body: Record<string, unknown> = wellFormed()
    delete body.hardware_drift
    fetchApiMock.mockResolvedValue(okResponse(async () => body))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when subscore_deltas is missing (WR-02)", async () => {
    const body: Record<string, unknown> = wellFormed()
    delete body.subscore_deltas
    fetchApiMock.mockResolvedValue(okResponse(async () => body))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when a side's subscores is missing (WR-02)", async () => {
    const body: Record<string, unknown> = wellFormed()
    const { subscores: _omit, ...noSubs } = summary("a")
    void _omit
    body.scan_a = noSubs
    fetchApiMock.mockResolvedValue(okResponse(async () => body))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("shows the comparison error card when hardware_drift is not an array (WR-02)", async () => {
    fetchApiMock.mockResolvedValue(
      okResponse(async () => ({ ...wellFormed(), hardware_drift: {} })),
    )
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText(ERROR_COPY)).toBeTruthy())
  })

  it("still renders the score card for a well-formed body", async () => {
    fetchApiMock.mockResolvedValue(okResponse(async () => wellFormed()))
    const view = await renderCompare()
    await waitFor(() => expect(view.getByText("Scan Comparison")).toBeTruthy())
    expect(view.queryByText(ERROR_COPY)).toBeNull()
  })
})
