import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { renderHook, waitFor, act } from "@testing-library/react"
import type { ReactNode } from "react"
import { ScanContext } from "@/context/ScanContext"
import { setupServer } from "msw/node"
import { http, HttpResponse, delay } from "msw"
import { useFindingStoryline } from "../useFindingStoryline"
import type { FindingStoryline } from "@/types/api"

// Mock fetchApi to call native fetch so MSW intercepts (idiom from useScanData.test.tsx).
vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

// 64-hex keys whose trailing digits identify the finding under test.
function key(n: number): string {
  return String(n).padStart(64, "0").replace(/[^0-9a-f]/g, "0")
}
const KEY_FAIL = "f".repeat(60) + "0500"
const KEY_SLOW = "f".repeat(60) + "0999"

function makeStoryline(overrides: Partial<FindingStoryline> = {}): FindingStoryline {
  return {
    finding_id: 7,
    finding_key: key(7),
    narrative: "RSA key sizes below 2048 bits are vulnerable to Shor's algorithm.",
    quantum_impact: "High — private key recovery becomes feasible with a CRQC.",
    remediation_guidance: "Reissue with a 3072-bit RSA key or migrate to ECDSA.",
    theme_slug: "undersized-rsa-keys",
    theme_title: "Replace undersized RSA keys",
    theme_score_lift: 4,
    theme_finding_count: 8,
    theme_closed_count: 6,
    theme_status: "themed",
    finding_position: 1,
    ...overrides,
  }
}

let requestedUrls: string[] = []

const server = setupServer(
  http.get("/api/findings/by-key/:key/storyline", async ({ request, params }) => {
    requestedUrls.push(request.url)
    if (params.key === KEY_FAIL) {
      return HttpResponse.json({ detail: "boom" }, { status: 500 })
    }
    if (params.key === KEY_SLOW) {
      await delay(50)
      return HttpResponse.json(makeStoryline())
    }
    // The key's trailing digits double as the finding_id the test expects back.
    return HttpResponse.json(
      makeStoryline({ finding_id: Number(params.key), finding_key: String(params.key) }),
    )
  }),
)

beforeAll(() => server.listen())
afterEach(() => {
  server.resetHandlers()
  requestedUrls = []
})
afterAll(() => server.close())

describe("useFindingStoryline", () => {
  it("fetches and returns data on a 200 response", async () => {
    const { result } = renderHook(() =>
      useFindingStoryline({ finding_key: key(7) }),
    )

    expect(result.current.loading).toBe(true)

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(result.current.data).not.toBeNull()
    expect(result.current.data?.finding_id).toBe(Number(key(7)))
    expect(result.current.error).toBeNull()
  })

  it("requests the by-key path and percent-encodes the key", async () => {
    const trickyKey = "a/b?c#d&e"
    const { result } = renderHook(() => useFindingStoryline({ finding_key: trickyKey }))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(requestedUrls).toHaveLength(1)
    // The raw URL must carry the key percent-encoded, never a raw "/" or "?".
    expect(requestedUrls[0]).toContain("/api/findings/by-key/a%2Fb%3Fc%23d%26e/storyline")
  })

  it("on a non-ok response, sets error and leaves data null — never a null-filled payload", async () => {
    const { result } = renderHook(() =>
      useFindingStoryline({ finding_key: KEY_FAIL }),
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(result.current.error).toBeTruthy()
    expect(typeof result.current.error).toBe("string")
    expect(result.current.data).toBeNull()
  })

  it("an id-less finding fetches the by-key URL with no title or segment param", async () => {
    // Only finding_key is needed: id (null or not) plays no part in the fetch.
    const finding = { id: null, finding_key: key(3), title: "No stable id" }
    const { result } = renderHook(() => useFindingStoryline(finding))

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(requestedUrls).toHaveLength(1)
    const requested = new URL(requestedUrls[0])
    expect(requested.pathname).toBe(`/api/findings/by-key/${key(3)}/storyline`)
    expect(requested.searchParams.has("title")).toBe(false)
    expect(requested.searchParams.has("segment")).toBe(false)
    expect(result.current.data).not.toBeNull()
    expect(result.current.error).toBeNull()
  })

  it("issues no request when finding is null (no finding selected)", async () => {
    const { result } = renderHook(() => useFindingStoryline(null))

    await new Promise((r) => setTimeout(r, 20))

    expect(requestedUrls).toHaveLength(0)
    expect(result.current.loading).toBe(false)
    expect(result.current.data).toBeNull()
    expect(result.current.error).toBeNull()
  })

  it("unmounting mid-flight performs no state update on the unmounted component", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {})

    const { unmount } = renderHook(() =>
      useFindingStoryline({ finding_key: KEY_SLOW }),
    )

    unmount()

    // Wait past the mocked 50ms server delay — if the hook were to call a
    // setter after unmount, React would log an "update on unmounted
    // component" warning here.
    await new Promise((r) => setTimeout(r, 100))

    expect(consoleError).not.toHaveBeenCalled()
    consoleError.mockRestore()
  })

  it("changing the selected finding re-issues the fetch and clears prior data synchronously", async () => {
    const { result, rerender } = renderHook(
      ({ finding }: { finding: { finding_key: string } }) => useFindingStoryline(finding),
      { initialProps: { finding: { finding_key: key(1) } } },
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(result.current.data?.finding_id).toBe(Number(key(1)))

    rerender({ finding: { finding_key: key(2) } })

    // Data must be cleared synchronously before the new fetch resolves —
    // the drawer must never show the prior finding's narrative under the
    // new finding's title.
    expect(result.current.data).toBeNull()
    expect(result.current.loading).toBe(true)

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(result.current.data?.finding_id).toBe(Number(key(2)))
    expect(requestedUrls).toHaveLength(2)
  })

  it("retry() re-issues the same request, sets loading true again, and clears error on success", async () => {
    let failNext = true
    server.use(
      http.get("/api/findings/by-key/:key/storyline", async () => {
        if (failNext) {
          failNext = false
          return HttpResponse.json({ detail: "transient" }, { status: 500 })
        }
        return HttpResponse.json(makeStoryline())
      }),
    )

    const { result } = renderHook(() =>
      useFindingStoryline({ finding_key: key(7) }),
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(result.current.error).toBeTruthy()
    expect(result.current.data).toBeNull()

    act(() => {
      result.current.retry()
    })

    expect(result.current.loading).toBe(true)

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(result.current.error).toBeNull()
    expect(result.current.data).not.toBeNull()
  })

  it("retry() does not blank an already-rendered panel if the second attempt also fails", async () => {
    server.use(
      http.get("/api/findings/by-key/:key/storyline", () =>
        HttpResponse.json({ detail: "still broken" }, { status: 500 }),
      ),
    )

    const { result } = renderHook(() =>
      useFindingStoryline({ finding_key: key(7) }),
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(result.current.error).toBeTruthy()
    const firstError = result.current.error

    act(() => {
      result.current.retry()
    })

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    // Still an error, still null data, and the same fixed copy — not blanked.
    expect(result.current.error).toBe(firstError)
    expect(result.current.data).toBeNull()
  })

  // Phase 264 D-13: the drawer asks for the lift of the scan the dashboard
  // has selected, the same scan the roadmap shows.
  function withScan(selectedScanId: string | null) {
    return function Wrapper({ children }: { children: ReactNode }) {
      return (
        <ScanContext.Provider value={{ selectedScanId, setSelectedScanId: () => {} }}>
          {children}
        </ScanContext.Provider>
      )
    }
  }

  it("sends the selected scan_id, percent-encoded", async () => {
    const { result } = renderHook(
      () => useFindingStoryline({ finding_key: key(7) }),
      { wrapper: withScan("2026-12-03T10:00:00+00:00") },
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(requestedUrls).toHaveLength(1)
    expect(requestedUrls[0]).toContain("scan_id=2026-12-03T10%3A00%3A00%2B00%3A00")
    expect(new URL(requestedUrls[0]).searchParams.get("scan_id")).toBe(
      "2026-12-03T10:00:00+00:00",
    )
  })

  it("omits scan_id when no scan is selected (latest)", async () => {
    const { result } = renderHook(
      () => useFindingStoryline({ finding_key: key(7) }),
      { wrapper: withScan(null) },
    )

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })

    expect(requestedUrls).toHaveLength(1)
    expect(new URL(requestedUrls[0]).searchParams.has("scan_id")).toBe(false)
  })

  it("re-fetches when the selected scan changes", async () => {
    let scan: string | null = "2026-12-03T10:00:00"
    function Wrapper({ children }: { children: ReactNode }) {
      return (
        <ScanContext.Provider value={{ selectedScanId: scan, setSelectedScanId: () => {} }}>
          {children}
        </ScanContext.Provider>
      )
    }
    const finding = { finding_key: key(7) }
    const { result, rerender } = renderHook(() => useFindingStoryline(finding), {
      wrapper: Wrapper,
    })

    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(requestedUrls).toHaveLength(1)

    scan = "2026-12-07T10:00:00"
    rerender()

    await waitFor(() => {
      expect(requestedUrls).toHaveLength(2)
    })
    await waitFor(() => {
      expect(result.current.loading).toBe(false)
    })
    expect(new URL(requestedUrls[1]).searchParams.get("scan_id")).toBe("2026-12-07T10:00:00")
  })
})
