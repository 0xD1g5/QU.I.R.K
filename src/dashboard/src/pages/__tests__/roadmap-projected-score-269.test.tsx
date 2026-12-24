/**
 * Phase 269 Plan 07 (A11Y-07, D-23): the Roadmap "Projected score" number
 * reuses --quantum-safe (light 5.96:1) instead of --ds-ok (4.28:1 on white).
 * index.css must stay untouched so every other --ds-ok surface is unchanged.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

vi.mock("cytoscape", () => {
  const core = {
    on: vi.fn(),
    edges: vi.fn(() => ({ style: vi.fn() })),
    style: vi.fn(),
    destroy: vi.fn(),
    zoom: vi.fn(() => 1),
    fit: vi.fn(),
  }
  const ctor = vi.fn(() => core) as unknown as { use: (...a: unknown[]) => void }
  ctor.use = vi.fn()
  return { default: ctor }
})
vi.mock("cytoscape-dagre", () => ({ default: {} }))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: true,
  error: null,
}
vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))

function fixture(projected: number | null) {
  return {
    roadmap: {
      nodes: [
        {
          id: "n1",
          title: "Rotate expiring TLS certificates",
          phase: "NOW",
          timeframe: "0-30 days",
          why: "Certificates expire within 30 days.",
          closure_state: null,
          slug: "rotate-expiring-certs",
          score_lift: null,
        },
      ],
    },
    burndown: null,
    excluded_cert_count: 0,
    projected_score: projected,
  }
}

afterEach(cleanup)

describe("RoadmapPage Projected score colour (269-07, D-23)", () => {
  it("colours the value with hsl(var(--quantum-safe)), not var(--ds-ok)", async () => {
    scanDataReturn = { data: fixture(84), loading: false, error: null }
    const { RoadmapPage } = await import("@/pages/roadmap")
    render(<RoadmapPage />)
    const heading = await screen.findByText("Projected Score")
    const span = heading.parentElement?.querySelector("p span") as HTMLElement
    expect(span).not.toBeNull()
    expect(span.textContent).toBe("84")
    expect(span.style.color).toBe("hsl(var(--quantum-safe))")
    expect(span.getAttribute("style") ?? "").not.toContain("--ds-ok")
  })

  it("omits the card when projected_score is null", async () => {
    scanDataReturn = { data: fixture(null), loading: false, error: null }
    const { RoadmapPage } = await import("@/pages/roadmap")
    render(<RoadmapPage />)
    expect(screen.queryByText("Projected Score")).not.toBeInTheDocument()
  })

  it("index.css keeps the shared tokens: light --quantum-safe 152 47% 30% clears 4.5:1 on white", () => {
    const css = readFileSync(resolve(__dirname, "../../index.css"), "utf8")
    expect(css).toMatch(/--quantum-safe:\s*152 47% 30%;/)
    expect(css).toMatch(/--ds-ok:\s*#2c8a5d;/)
    expect(css).toMatch(/--ds-ok:\s*#3fa876;/)

    const [h, s, l] = [152, 0.47, 0.3]
    const a = s * Math.min(l, 1 - l)
    const f = (n: number) => {
      const k = (n + h / 30) % 12
      return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))
    }
    const lin = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    const lum = 0.2126 * lin(f(0)) + 0.7152 * lin(f(8)) + 0.0722 * lin(f(4))
    const ratio = 1.05 / (lum + 0.05)
    expect(ratio).toBeGreaterThanOrEqual(4.5)
  })
})
