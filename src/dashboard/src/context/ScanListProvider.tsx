import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { ReactNode } from "react"
import { useLocation } from "react-router-dom"
import type { ScanSession } from "@/types/api"
import { fetchApi } from "@/lib/api"
import { useSelectedScan } from "@/hooks/useSelectedScan"
import { ScanListContext } from "@/context/ScanListContext"

// Phase 269 D-13. One /api/scans fetch shared by ScanSelector, ScanDateBadge and
// scan-history. Refetches (never polls) on a route change, and once when the selected
// scan id is absent from the list. Must be mounted inside <BrowserRouter>.
export function ScanListProvider({ children }: { children: ReactNode }) {
  const { selectedScanId } = useSelectedScan()
  const { pathname } = useLocation()
  const [sessions, setSessions] = useState<ScanSession[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [fetching, setFetching] = useState(false)
  const inFlight = useRef(false)
  const mounted = useRef(false)
  // State, not a ref, so `refreshing` below can read it during render (IN-04).
  const [refetchedFor, setRefetchedFor] = useState<ReadonlySet<string>>(() => new Set())

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  // Review WR-06: a request made while a fetch is in flight is recorded and replayed
  // once that fetch settles (a trailing refresh), so a navigation or refresh() during a
  // slow fetch is never dropped. Requests during one fetch coalesce into ONE replay.
  // `key` is the pathname for route-driven calls: a repeat for the pathname the
  // in-flight fetch was started for (StrictMode's double effect) is not a new request.
  const pending = useRef(false)
  const pendingKey = useRef<string | null>(null)
  const inFlightKey = useRef<string | null>(null)

  const load = useCallback((key?: string) => {
    if (inFlight.current) {
      if (key === undefined || key !== inFlightKey.current || pending.current) {
        pending.current = true
        pendingKey.current = key ?? null
      }
      return
    }
    inFlight.current = true
    inFlightKey.current = key ?? null
    setFetching(true)
    async function fetchOnce() {
      try {
        const resp = await fetchApi("/api/scans")
        if (!resp.ok) {
          if (!mounted.current) return
          if (resp.status === 401) setError("Authentication required")
          else if (resp.status === 403) setError("Request blocked")
          else if (resp.status === 429) {
            const retryAfter = resp.headers.get("Retry-After") ?? "60"
            setError(`Too many requests. Wait ${retryAfter} seconds and try again.`)
          } else setError(`API error: ${resp.status} ${resp.statusText}`)
          return
        }
        const data: ScanSession[] = await resp.json()
        if (mounted.current) {
          setSessions(data)
          setError(null)
        }
      } catch (err) {
        if (mounted.current) {
          setError(err instanceof Error ? err.message : "Failed to load scan list")
        }
      } finally {
        if (mounted.current) setLoading(false)
      }
    }
    async function run() {
      try {
        await fetchOnce()
        while (pending.current && mounted.current) {
          pending.current = false
          inFlightKey.current = pendingKey.current
          await fetchOnce()
        }
      } finally {
        inFlight.current = false
        inFlightKey.current = null
        pending.current = false
        if (mounted.current) setFetching(false)
      }
    }
    void run()
  }, [])

  // Initial fetch and one refetch per route change (declared first so it claims the
  // in-flight slot before the missing-id rule below sees it).
  useEffect(() => {
    load(pathname)
  }, [pathname, load])

  // Missing-id rule, re-evaluated whenever a fetch settles.
  useEffect(() => {
    if (!selectedScanId || loading || fetching || inFlight.current) return
    if (sessions.some(s => s.scan_id === selectedScanId)) return
    if (refetchedFor.has(selectedScanId)) return
    setRefetchedFor(prev => new Set(prev).add(selectedScanId))
    load()
  }, [selectedScanId, sessions, loading, fetching, load, refetchedFor])

  // Review IN-04: lets the badge tell "still looking" from "not in the list", so a
  // finished job's new id never flashes "date unavailable" before its refetch lands.
  const selectedMissing =
    !!selectedScanId && !loading && !sessions.some(s => s.scan_id === selectedScanId)
  const refreshing =
    fetching || (selectedMissing && !refetchedFor.has(selectedScanId as string))

  // Review IN-03: memoized so a pathname change or a `fetching` toggle that changes
  // none of these fields does not re-render every consumer. `refresh` is public API
  // (ScanListContextValue) for a caller that has just changed the scan set, e.g.
  // after a delete; it always requests a fresh list, replayed after any in-flight
  // fetch (WR-06). No component calls it today; the route and missing-id rules
  // above cover every current refresh trigger.
  const refresh = useCallback(() => load(), [load])
  const value = useMemo(
    () => ({ sessions, loading, error, refresh, refreshing }),
    [sessions, loading, error, refresh, refreshing],
  )

  return (
    <ScanListContext.Provider value={value}>
      {children}
    </ScanListContext.Provider>
  )
}
