/**
 * Phase 195 Plan 05 — exposure-map.tsx component tests (MAP-02).
 *
 * Cytoscape is mocked/shallow (this repo's render-test convention — see
 * cbom-cytoscape-catch.test.tsx / feedback_recharts_static_children): these
 * tests assert on the React-rendered scaffold (empty-state, legend,
 * score-firewall note, container presence, evidence reachability), never on
 * canvas-internal rendering.
 */
import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, waitFor } from "@testing-library/react"

vi.mock("cytoscape", () => {
  const mockCyCore = {
    on: vi.fn(),
    style: vi.fn(),
    destroy: vi.fn(),
    zoom: vi.fn(() => 1),
    fit: vi.fn(),
  }
  const ctor = vi.fn(() => mockCyCore) as unknown as {
    (...args: unknown[]): typeof mockCyCore
    use: (...args: unknown[]) => void
  }
  ctor.use = vi.fn()
  return { default: ctor }
})
vi.mock("cytoscape-dagre", () => ({ default: {} }))

vi.mock("@/lib/api", () => ({
  fetchApi: vi.fn(),
}))

import { fetchApi } from "@/lib/api"
import { ExposureMapPage } from "@/pages/exposure-map"

const mockFetchApi = fetchApi as ReturnType<typeof vi.fn>

function mockResponse(body: unknown, ok = true, status = 200) {
  return {
    ok,
    status,
    json: async () => body,
  }
}

describe("ExposureMapPage", () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it("(a) renders the empty-state EmptyStateCard and no graph container when there are zero edges", async () => {
    mockFetchApi.mockResolvedValue(mockResponse({ nodes: [], edges: [] }))

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("No path data available")).toBeDefined()
    })

    // role="status" — EmptyStateCard's Card wrapper
    expect(screen.getByRole("status")).toBeDefined()
    // No Cytoscape canvas container (role="img" graph container) rendered
    expect(screen.queryByRole("img")).toBeNull()
  })

  it("(b) renders the graph container and makes edge evidence reachable without hover", async () => {
    mockFetchApi.mockResolvedValue(
      mockResponse({
        nodes: [
          { id: "host-a", label: "host-a:443", is_crown_jewel: false },
          { id: "host-b", label: "host-b:443", is_crown_jewel: true },
        ],
        edges: [
          {
            source: "host-a",
            target: "host-b",
            edge_type: "key_reuse",
            evidence: "Key reuse: these endpoints share SPKI fingerprint abc123.",
          },
        ],
      }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByRole("img")).toBeDefined()
    })

    // Evidence reachable via the sr-only fallback list (aria-label), not
    // gated behind a hover interaction.
    expect(
      screen.getByLabelText(/Key reuse: these endpoints share SPKI fingerprint abc123\./i),
    ).toBeDefined()
  })

  it("(d) drops a dangling edge (endpoint absent from nodes) instead of crashing the render", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {})
    try {
      mockFetchApi.mockResolvedValue(
        mockResponse({
          nodes: [
            { id: "host-a", label: "host-a:443", is_crown_jewel: false },
            { id: "host-b", label: "host-b:443", is_crown_jewel: false },
          ],
          edges: [
            {
              source: "host-a",
              target: "host-b",
              edge_type: "key_reuse",
              evidence: "Valid edge: host-a and host-b share SPKI fingerprint abc123.",
            },
            {
              // Dangling: `ghost-node` is not in `nodes` — cytoscape would throw
              // synchronously on this without the WR-01 filter.
              source: "host-a",
              target: "ghost-node",
              edge_type: "hardware_bridge",
              evidence: "Dangling edge: references ghost-node which was never emitted.",
            },
          ],
        }),
      )

      render(<ExposureMapPage />)

      // Graph container renders (no crash / error message) — the valid subset shows.
      await waitFor(() => {
        expect(screen.getByRole("img")).toBeDefined()
      })

      // Valid edge's evidence is reachable...
      expect(
        screen.getByLabelText(/Valid edge: host-a and host-b share SPKI fingerprint abc123\./i),
      ).toBeDefined()
      // ...but the dangling edge is dropped from every consumer (sr-only list).
      expect(screen.queryByLabelText(/Dangling edge: references ghost-node/i)).toBeNull()
      // The drop is observable, not silent. The warn fires from a useEffect that
      // may flush after the graph container renders, so await it.
      await waitFor(() => {
        expect(warnSpy).toHaveBeenCalledWith(
          expect.stringContaining("dropped 1 edge(s)"),
        )
      })
    } finally {
      warnSpy.mockRestore()
    }
  })

  it("(c) renders the Tier A legend entries and the score-firewall note", async () => {
    mockFetchApi.mockResolvedValue(
      mockResponse({
        nodes: [
          { id: "host-a", label: "host-a:443", is_crown_jewel: false },
          { id: "host-b", label: "host-b:443", is_crown_jewel: false },
        ],
        edges: [
          {
            source: "host-a",
            target: "host-b",
            edge_type: "hardware_bridge",
            evidence: "Confirmed hardware crypto-bridge: device-1 bridges host-a to host-b.",
          },
        ],
      }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("Edge types")).toBeDefined()
    })

    expect(screen.getByText("Key-reuse cluster")).toBeDefined()
    expect(screen.getByText("Hardware crypto-bridge")).toBeDefined()
    // Tier B row must NOT be present (195-SPIKE-DECISION.md: DECISION DEFERRED)
    expect(screen.queryByText("Declared reachability")).toBeNull()

    // Score-firewall reassurance note — always visible
    expect(
      screen.getByText(/does not affect the quantum-readiness score/i),
    ).toBeDefined()
  })

  it("states the exposure map could not be computed and shows the server's failure reason", async () => {
    const reason =
      "Exposure-map derivation failed; this is a computation error, not a verified zero-exposure result. See the API server log for the cause."
    mockFetchApi.mockResolvedValue(
      mockResponse({ nodes: [], edges: [], unavailable_reason: reason }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("Exposure map could not be computed")).toBeDefined()
    })
    expect(screen.getByText(reason)).toBeDefined()
    expect(screen.queryByText(/No path data available/)).toBeNull()
    expect(screen.queryByText(/Nothing is fabricated/)).toBeNull()
    expect(screen.queryByRole("img")).toBeNull()
    expect(screen.queryByLabelText("Zoom in")).toBeNull()
    expect(screen.queryByText("Edge types")).toBeNull()
    expect(screen.getByText(/does not affect the quantum-readiness score/i)).toBeDefined()
  })

  it("shows the no-completed-scan reason instead of the honest-absence card", async () => {
    const reason =
      "No completed scan yet; the exposure map is drawn once a scan finishes, not from a running or interrupted scan's partial rows."
    mockFetchApi.mockResolvedValue(
      mockResponse({ nodes: [], edges: [], unavailable_reason: reason }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("Exposure map could not be computed")).toBeDefined()
    })
    expect(screen.getByText(reason)).toBeDefined()
    expect(screen.queryByText(/No path data available/)).toBeNull()
    expect(screen.queryByText(/Nothing is fabricated/)).toBeNull()
    expect(screen.getByText(/does not affect the quantum-readiness score/i)).toBeDefined()
  })

  it("keeps the honest-absence card when the reason is null and there are no edges", async () => {
    mockFetchApi.mockResolvedValue(
      mockResponse({ nodes: [], edges: [], unavailable_reason: null }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("No path data available")).toBeDefined()
    })
    expect(screen.queryByText(/could not be computed/)).toBeNull()
    expect(screen.getByText(/does not affect the quantum-readiness score/i)).toBeDefined()
  })

  it("treats a whitespace-only reason as no reason", async () => {
    mockFetchApi.mockResolvedValue(
      mockResponse({ nodes: [], edges: [], unavailable_reason: "   " }),
    )

    render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("No path data available")).toBeDefined()
    })
    expect(screen.queryByText(/could not be computed/)).toBeNull()
  })

  it("renders HTML in the reason as literal text", async () => {
    const reason = "Failed <b>x</b> badly"
    mockFetchApi.mockResolvedValue(
      mockResponse({ nodes: [], edges: [], unavailable_reason: reason }),
    )

    const { container } = render(<ExposureMapPage />)

    await waitFor(() => {
      expect(screen.getByText("Exposure map could not be computed")).toBeDefined()
    })
    expect(screen.getByText(reason)).toBeDefined()
    expect(container.querySelector("b")).toBeNull()
  })
})
