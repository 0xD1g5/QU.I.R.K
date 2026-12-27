import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { renderHook, waitFor, act } from "@testing-library/react"
import { setupServer } from "msw/node"
import { http, HttpResponse } from "msw"
import { MemoryRouter, useNavigate } from "react-router-dom"
import { useEffect, useState } from "react"
import type { ReactNode } from "react"
import { ScanContext } from "@/context/ScanContext"
import { ScanListProvider } from "../ScanListProvider"
import { useScanList } from "@/hooks/useScanList"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

const server = setupServer()
beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const mk = (id: string) => ({ scan_id: id, scanned_at: "2026-09-04T15:12:58+00:00", total_endpoints: 1 })

let setSel: (id: string | null) => void = () => {}
let nav: (to: string) => void = () => {}

function Probe({ children }: { children: ReactNode }) {
  const [sel, setSelected] = useState<string | null>(null)
  const navigate = useNavigate()
  useEffect(() => {
    setSel = setSelected
    nav = navigate
  }, [navigate, setSelected])
  return (
    <ScanContext.Provider value={{ selectedScanId: sel, setSelectedScanId: setSelected }}>
      <ScanListProvider>{children}</ScanListProvider>
    </ScanContext.Provider>
  )
}

function wrapper({ children }: { children: ReactNode }) {
  return (
    <MemoryRouter>
      <Probe>{children}</Probe>
    </MemoryRouter>
  )
}

function counting(listFor: (n: number) => unknown[], delayMs = 0) {
  const state = { n: 0 }
  server.use(
    http.get("/api/scans", async () => {
      state.n++
      if (delayMs) await new Promise(r => setTimeout(r, delayMs))
      return HttpResponse.json(listFor(state.n))
    }),
  )
  return state
}

const settle = () => new Promise(r => setTimeout(r, 60))

describe("ScanListProvider — D-13 shared scan list", () => {
  it("fetches once on mount; loading true then false", async () => {
    const c = counting(() => [mk("a")])
    const { result } = renderHook(() => useScanList(), { wrapper })
    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.loading).toBe(false))
    await settle()
    expect(c.n).toBe(1)
    expect(result.current.sessions).toHaveLength(1)
  })

  it("refetches exactly once for a selected id missing from the list, and not again", async () => {
    const c = counting(() => [mk("a")])
    const { result, rerender } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => setSel("zzz"))
    await waitFor(() => expect(c.n).toBe(2))
    await settle()
    rerender()
    await settle()
    expect(c.n).toBe(2)
  })

  it("does not refetch for an id already in the list", async () => {
    const c = counting(() => [mk("a"), mk("b")])
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => setSel("b"))
    await settle()
    expect(c.n).toBe(1)
  })

  it("re-evaluates the missing-id rule after an in-flight fetch settles (W9)", async () => {
    // Fetch 1 is slow; the id is selected while it is in flight and is absent from it.
    const c = counting(n => (n >= 2 ? [mk("a"), mk("late")] : [mk("a")]), 80)
    const { result } = renderHook(() => useScanList(), { wrapper })
    act(() => setSel("late"))
    await waitFor(() => expect(result.current.loading).toBe(false))
    await waitFor(() => expect(c.n).toBe(2))
    await waitFor(() => expect(result.current.sessions).toHaveLength(2))
    await settle()
    expect(c.n).toBe(2)
  })

  it("W9: no extra request when the in-flight response already holds the id", async () => {
    const c = counting(() => [mk("a"), mk("late")], 80)
    const { result } = renderHook(() => useScanList(), { wrapper })
    act(() => setSel("late"))
    await waitFor(() => expect(result.current.loading).toBe(false))
    await settle()
    expect(c.n).toBe(1)
  })

  it("a route change triggers exactly one request", async () => {
    const c = counting(() => [mk("a")])
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => nav("/findings"))
    await waitFor(() => expect(c.n).toBe(2))
    await settle()
    expect(c.n).toBe(2)
  })

  it("coalesces a selection change and a navigate in one tick into one request", async () => {
    const c = counting(() => [mk("a"), mk("new")], 20)
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => {
      setSel("new")
      nav("/")
      nav("/findings")
    })
    await settle()
    await settle()
    expect(c.n).toBe(2)
  })

  it("keeps the previous sessions and loading=false during a refresh", async () => {
    counting(() => [mk("a")], 60)
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => nav("/x"))
    expect(result.current.loading).toBe(false)
    expect(result.current.sessions).toHaveLength(1)
    await settle()
  })

  it("a failing refresh sets error and keeps the previous sessions", async () => {
    let n = 0
    server.use(
      http.get("/api/scans", () => {
        n++
        return n === 1
          ? HttpResponse.json([mk("a")])
          : new HttpResponse(null, { status: 500, statusText: "Internal Server Error" })
      }),
    )
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBeNull()
    act(() => nav("/y"))
    await waitFor(() => expect(result.current.error).toBeTruthy())
    expect(result.current.sessions).toHaveLength(1)
  })

  // Phase 269 review WR-06: a refresh requested while a fetch is in flight is replayed once
  // after it, never dropped.
  it("WR-06: a navigate during a delayed fetch produces exactly two requests", async () => {
    const c = counting(() => [mk("a")], 80)
    const { result } = renderHook(() => useScanList(), { wrapper })
    act(() => nav("/findings"))
    await waitFor(() => expect(result.current.loading).toBe(false))
    await waitFor(() => expect(c.n).toBe(2))
    await settle()
    await settle()
    expect(c.n).toBe(2)
  })

  it("WR-06: several navigates during one in-flight fetch coalesce into one trailing request", async () => {
    const c = counting(() => [mk("a")], 80)
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => nav("/a"))
    act(() => nav("/b"))
    act(() => nav("/c"))
    await waitFor(() => expect(c.n).toBe(3))
    await settle()
    await settle()
    expect(c.n).toBe(3)
  })

  it("WR-06: refresh() during an in-flight fetch is replayed after it", async () => {
    const c = counting(n => (n >= 2 ? [mk("a"), mk("cli")] : [mk("a")]), 80)
    const { result } = renderHook(() => useScanList(), { wrapper })
    act(() => result.current.refresh())
    await waitFor(() => expect(c.n).toBe(2))
    await waitFor(() => expect(result.current.sessions).toHaveLength(2))
    await settle()
    await settle()
    expect(c.n).toBe(2)
  })

  it("IN-03: the context value keeps its identity across a provider re-render with no state change", async () => {
    counting(() => [mk("a")])
    const { result, rerender } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    await settle()
    const first = result.current
    rerender()
    expect(result.current).toBe(first)
  })

  it("IN-04: refreshing is true from the render a missing id is selected until its refetch settles", async () => {
    const c = counting(n => (n >= 2 ? [mk("a"), mk("new")] : [mk("a")]), 40)
    const { result } = renderHook(() => useScanList(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))
    await settle()
    expect(result.current.refreshing).toBe(false)
    act(() => setSel("new"))
    expect(result.current.refreshing).toBe(true)
    await waitFor(() => expect(result.current.sessions).toHaveLength(2))
    await waitFor(() => expect(result.current.refreshing).toBe(false))
    expect(c.n).toBe(2)
  })
})
