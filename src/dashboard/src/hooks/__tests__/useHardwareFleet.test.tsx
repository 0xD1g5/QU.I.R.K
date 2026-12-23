import { describe, it, expect, vi, afterEach } from "vitest"
import { renderHook, waitFor } from "@testing-library/react"
import { useHardwareFleet } from "../useHardwareFleet"

const fetchApiMock = vi.fn()
vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetchApiMock(path, options),
}))

afterEach(() => {
  fetchApiMock.mockReset()
})

describe("useHardwareFleet", () => {
  it("useHardwareFleet requests /api/hardware/fleet through fetchApi", async () => {
    fetchApiMock.mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers(),
      json: async () => ({ devices: [] }),
    })
    const { result } = renderHook(() => useHardwareFleet())
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(fetchApiMock).toHaveBeenCalledTimes(1)
    expect(fetchApiMock.mock.calls[0][0]).toBe("/api/hardware/fleet")
    expect(result.current.data).toEqual({ devices: [] })
    expect(result.current.error).toBeNull()
  })

  it("useHardwareFleet maps 401, 403 and 429 to the shared error copy", async () => {
    const cases: Array<[number, string]> = [
      [401, "Authentication required"],
      [403, "Request blocked"],
      [429, "Too many requests. Wait 7 seconds and try again."],
    ]
    for (const [status, copy] of cases) {
      fetchApiMock.mockResolvedValue({
        ok: false,
        status,
        headers: new Headers({ "Retry-After": "7" }),
        json: async () => ({}),
      })
      const { result, unmount } = renderHook(() => useHardwareFleet())
      await waitFor(() => expect(result.current.loading).toBe(false))
      expect(result.current.error).toBe(copy)
      unmount()
    }
  })
})
