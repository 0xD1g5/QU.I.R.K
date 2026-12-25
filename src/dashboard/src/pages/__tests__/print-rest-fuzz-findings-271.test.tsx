/**
 * Phase 271 D-09(4): the /print page (the dashboard's Export PDF source)
 * renders the five REST fuzz findings it receives, each with its D-01 severity
 * on the same table row. The titles and severities are what both derivers emit
 * (tests/test_rest_fuzz_surfaces_271.py proves that side); this proves the page
 * shows them without dropping or re-labelling any.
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

const FUZZ: Array<[string, string, string]> = [
  ["CRITICAL", "10.236.128.1", "JWT algorithm confusion: server accepted a forged HS256 token"],
  ["HIGH", "10.236.129.1", "Weak TLS cipher suites accepted"],
  ["LOW", "10.236.130.1", "Legacy TLS versions allowed (TLS 1.0/1.1)"],
  ["MEDIUM", "10.236.131.1", "HSTS header missing on HTTPS API"],
  [
    "MEDIUM",
    "10.236.132.1",
    "Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)",
  ],
]

function makeScanFixture() {
  return {
    meta: { scan_id: "1", scanned_at: "2026-12-02T09:00:00Z", total_endpoints: 5, total_findings: 5 },
    score: {
      score: 40,
      rating: "POOR",
      rating_cap_reason: null,
      subscores: {
        hygiene: 20, modern_tls: 19, identity_trust: 10,
        agility_signals: 25, data_at_rest: 21, data_in_motion: 18,
      },
      drivers: [],
    },
    confidence: { confidence_score: 64, confidence_rating: "LOW", factor_breakdown: {} },
    findings: FUZZ.map(([severity, host, title], i) => ({
      id: i + 1,
      severity,
      host,
      port: 443,
      title,
      description: "",
      recommendation: "",
      quantum_risk: null,
      source: "rest_fuzz",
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

describe("PrintPage REST fuzz findings (Phase 271)", () => {
  it("renders every REST fuzz title with its D-01 severity on the same row", async () => {
    scanDataReturn = { data: makeScanFixture(), loading: false, error: null }
    const { PrintPage } = await import("@/pages/print")
    const { container } = render(<PrintPage />)

    const rows = Array.from(container.querySelectorAll("tr"))
    expect(FUZZ).toHaveLength(5)
    for (const [severity, host, title] of FUZZ) {
      const row = rows.find((r) => (r.textContent ?? "").includes(title))
      expect(row, `no /print row for "${title}"`).toBeDefined()
      const badge = row!.querySelector(".badge")
      expect(badge?.textContent).toBe(severity)
      expect(row!.textContent).toContain(host)
    }
  })

  it("renders exactly five fuzz rows and no empty-findings placeholder", async () => {
    scanDataReturn = { data: makeScanFixture(), loading: false, error: null }
    const { PrintPage } = await import("@/pages/print")
    const { container } = render(<PrintPage />)

    const titles = new Set(FUZZ.map(([, , t]) => t))
    const fuzzRows = Array.from(container.querySelectorAll("tr")).filter((r) =>
      Array.from(titles).some((t) => (r.textContent ?? "").includes(t)),
    )
    expect(fuzzRows).toHaveLength(5)
    expect(container.textContent).not.toContain("No findings recorded.")
  })
})
