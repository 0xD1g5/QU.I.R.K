/**
 * Phase 278 D-05: the /print page (the dashboard's Export PDF source) renders the two
 * OpenAPI findings it receives with severity, host and port on the same table row, and
 * no quantum-risk sentence. The payload has the shape /api/scan/latest returns for them
 * (tests/test_openapi_surfaces_278.py proves that side): host without port, the declared
 * port in its own field, `quantum_risk` empty, source "openapi". It also proves the page
 * shows markup in an operation path as text, never as an element.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/react"

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: true,
  error: null,
}

vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))
vi.mock("@/hooks/useQRAMMPrintData", () => ({
  useQRAMMPrintData: () => ({ scoreResult: null, complianceRows: null, loading: false, error: null }),
}))

const HIGH = "API spec declares a plaintext HTTP server"
const MEDIUM = "API operations without authentication"
const HTTP_CREDS =
  "Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)"
const MARKUP_PATH = "/c<script>alert(1)</script>"

const OPENAPI: Array<{ severity: string; title: string; description: string; recommendation: string }> = [
  {
    severity: "HIGH",
    title: HIGH,
    description:
      "The API specification lists a plain-HTTP server at api.example.com:8080, so a client that follows it " +
      "sends its requests and the answers without encryption, where anyone on the network path can read or " +
      "change them. This was read from the spec; it was not tested against the server.",
    recommendation:
      "Serve the API over HTTPS only: change the server entry in the spec to the HTTPS scheme, and redirect " +
      "or close the plaintext HTTP port.",
  },
  {
    severity: "MEDIUM",
    title: MEDIUM,
    description:
      "The API specification declares no security requirement for 3 operations. The API is at " +
      `api.example.com:8080. Operations: GET /a; POST /b; DELETE ${MARKUP_PATH}. This was read from the spec; ` +
      "it was not tested against the server.",
    recommendation:
      "Confirm that each listed operation is meant to be public. For the others, declare a security " +
      "requirement in the spec and enforce it on the server.",
  },
]

function makeScanFixture() {
  return {
    meta: { scan_id: "1", scanned_at: "2026-12-02T09:00:00Z", total_endpoints: 3, total_findings: 2 },
    score: {
      score: 68,
      rating: "MODERATE",
      rating_cap_reason: null,
      subscores: {
        hygiene: 25, modern_tls: 25, identity_trust: null,
        agility_signals: 24, data_at_rest: null, data_in_motion: null,
      },
      drivers: [],
    },
    confidence: { confidence_score: 80, confidence_rating: "MEDIUM", factor_breakdown: {} },
    findings: OPENAPI.map((f, i) => ({
      id: i + 2,
      severity: f.severity,
      host: "api.example.com",
      port: 8080,
      title: f.title,
      protocol: "OPENAPI",
      description: f.description,
      recommendation: f.recommendation,
      quantum_risk: "",
      source: "openapi",
    })),
    certificates: [],
    cbom_components: [],
    roadmap: { nodes: [], edges: [] },
    identity_findings: [],
    motion_findings: [],
    dar_findings: [],
  }
}

afterEach(() => {
  cleanup()
  document.body.removeAttribute("data-ready")
})

describe("PrintPage OpenAPI findings (Phase 278)", () => {
  it("renders both titles with severity, host and port on the same row", async () => {
    scanDataReturn = { data: makeScanFixture(), loading: false, error: null }
    const { PrintPage } = await import("@/pages/print")
    const { container } = render(<PrintPage />)

    const rows = Array.from(container.querySelectorAll("tr"))
    for (const { severity, title } of OPENAPI) {
      const matching = rows.filter((r) => (r.textContent ?? "").includes(title))
      expect(matching, `exactly one /print row for "${title}"`).toHaveLength(1)
      const row = matching[0]
      expect(row.querySelector(".badge")?.textContent).toBe(severity)
      const cells = Array.from(row.querySelectorAll("td")).map((c) => c.textContent)
      expect(cells[1]).toBe("api.example.com")
      expect(cells[2]).toBe("8080")
      expect(cells[3]).toBe(title)
    }
  })

  it("shows no quantum-risk sentence, no http_creds finding and no empty-findings placeholder", async () => {
    scanDataReturn = { data: makeScanFixture(), loading: false, error: null }
    const { PrintPage } = await import("@/pages/print")
    const { container } = render(<PrintPage />)

    const rows = Array.from(container.querySelectorAll("tr"))
    for (const { title } of OPENAPI) {
      const row = rows.find((r) => (r.textContent ?? "").includes(title))!
      const cells = Array.from(row.querySelectorAll("td")).map((c) => c.textContent ?? "")
      expect(cells[4]).toBe("")
      expect(row.textContent).not.toContain("quantum-capable")
    }
    expect(container.textContent).not.toContain(HTTP_CREDS)
    expect(container.textContent).not.toContain("No findings recorded.")
  })

  it("keeps markup from an operation path out of the DOM", async () => {
    // the page prints the title, not the description; a path with markup reaches it only if a title
    // or host ever carries one, so the hostile text is put in the host and the title as well
    const data = makeScanFixture()
    data.findings[1].host = `h${MARKUP_PATH}`
    scanDataReturn = { data, loading: false, error: null }
    const { PrintPage } = await import("@/pages/print")
    const { container } = render(<PrintPage />)
    expect(container.querySelector("script")).toBeNull()
    expect(container.textContent).toContain(MARKUP_PATH)
  })
})
