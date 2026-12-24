/**
 * Phase 268 IN-02: the REAL useCompareData hook (only fetchApi is stubbed) fails closed
 * on a compare status this build does not know.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { renderHook, waitFor, cleanup } from "@testing-library/react"

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({
  fetchApi: (...args: unknown[]) => fetchApiMock(...args),
}))

const side = (id: string, status?: unknown) => ({
  scan_id: id,
  scanned_at: "2026-09-13T23:22:00Z",
  score: 50,
  subscores: {},
  rating: "FAIR",
  ...(status === undefined ? {} : { status }),
})

function body(a?: unknown, b?: unknown) {
  return {
    scan_a: side("a", a),
    scan_b: side("b", b),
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

async function load(json: unknown) {
  fetchApiMock.mockResolvedValue({
    ok: true, status: 200, statusText: "OK", headers: new Headers(), json: async () => json,
  })
  const { useCompareData } = await import("@/hooks/useCompareData")
  const { result } = renderHook(() => useCompareData("a", "b"))
  await waitFor(() => expect(result.current.data).not.toBeNull())
  return result.current.data!
}

beforeEach(() => fetchApiMock.mockReset())
afterEach(() => cleanup())

describe("useCompareData status normalisation (IN-02)", () => {
  it("turns an unknown status into incomplete", async () => {
    const data = await load(body("failed", "cancelled"))
    expect(data.scan_a.status).toBe("incomplete")
    expect(data.scan_b.status).toBe("incomplete")
  })

  it("keeps complete and running, and leaves an absent status absent", async () => {
    const data = await load(body("complete", "running"))
    expect(data.scan_a.status).toBe("complete")
    expect(data.scan_b.status).toBe("running")
    const old = await load(body(undefined, undefined))
    expect(old.scan_a.status).toBeUndefined()
  })
})
