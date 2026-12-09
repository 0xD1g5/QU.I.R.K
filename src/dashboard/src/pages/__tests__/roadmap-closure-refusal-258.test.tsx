/**
 * Phase 258 CAL-05 / D-10: the Roadmap's Remediation Burndown never shows a
 * table beside a refusal. The API sends the scan's stored closure state:
 * - a refusal: `unavailable_reason` is the shared sentence the reports print and
 *   `refusal_reason_key` is set. The page shows the sentence styled as a refusal
 *   (role="status"), and no table, even if buckets were sent;
 * - no stored record: "Closure state was not recorded for this scan.", muted, no table;
 * - closure ran: the bucket table.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup, waitFor } from "@testing-library/react"

vi.mock("cytoscape", () => {
  const core = {
    on: vi.fn(),
    edges: vi.fn(() => ({ style: vi.fn() })),
    style: vi.fn(),
    destroy: vi.fn(),
    zoom: vi.fn(() => 1),
    fit: vi.fn(),
  }
  const ctor = vi.fn(() => core) as unknown as {
    (...args: unknown[]): typeof core
    use: (...args: unknown[]) => void
  }
  ctor.use = vi.fn()
  return { default: ctor }
})
vi.mock("cytoscape-dagre", () => ({ default: {} }))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null, loading: true, error: null,
}
vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))

const REFUSAL = "Closure not computed: scan scope differs from the prior scan."
const NOT_RECORDED = "Closure state was not recorded for this scan."
const BUCKET = {
  bucket: "cnsa_2030", date: "2030-01-01", standard: "CNSA 2.0",
  fingerprints: 7, open: 5, closed: 1, not_observed: 1, resurfaced: 0, open_like: 6,
}

async function renderRoadmap(burndown: unknown) {
  scanDataReturn = {
    data: {
      roadmap: {
        nodes: [{
          id: "n1", title: "Rotate expiring TLS certificates", phase: "NOW", timeframe: "0-30 days",
          why: "Certificates expire within 30 days.", closure_state: null, slug: "rotate", score_lift: null,
        }],
      },
      burndown,
      excluded_cert_count: 0,
      projected_score: null,
    },
    loading: false,
    error: null,
  }
  const { RoadmapPage } = await import("@/pages/roadmap")
  const view = render(<RoadmapPage />)
  await waitFor(() => expect(screen.getByText("Remediation Burndown")).toBeInTheDocument())
  return view
}

afterEach(() => cleanup())

describe("Roadmap closure refusal (258 D-10)", () => {
  it("roadmap shows the closure refusal sentence and no burndown table when closure was refused", async () => {
    // Buckets are present on purpose: a refusal must win over any table data.
    const view = await renderRoadmap({
      buckets: [BUCKET], unavailable_reason: REFUSAL, refusal_reason_key: "refused_scope_mismatch",
    })
    const refusal = screen.getByText(REFUSAL)
    expect(refusal.getAttribute("role")).toBe("status")
    expect(refusal.hasAttribute("data-closure-refusal")).toBe(true)
    expect(refusal.className).not.toContain("text-muted-foreground")
    expect(view.container.querySelector("table")).toBeNull()
  })

  it("roadmap shows the not-recorded sentence and no burndown table for a scan without a closure record", async () => {
    const view = await renderRoadmap({ buckets: [], unavailable_reason: NOT_RECORDED, refusal_reason_key: null })
    const note = screen.getByText(NOT_RECORDED)
    expect(note.hasAttribute("data-closure-refusal")).toBe(false)
    expect(note.className).toContain("text-muted-foreground")
    expect(view.container.querySelector("table")).toBeNull()
  })

  it("roadmap shows the burndown table when closure ran", async () => {
    const view = await renderRoadmap({ buckets: [BUCKET], unavailable_reason: null, refusal_reason_key: null })
    expect(view.container.querySelector("table")).not.toBeNull()
    expect(screen.getByText("CNSA 2.0")).toBeInTheDocument()
    expect(view.container.querySelector("[data-closure-refusal]")).toBeNull()
  })
})
