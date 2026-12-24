import { useCallback, useEffect, useRef, useState } from "react"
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
  const refetchedFor = useRef<Set<string>>(new Set())

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(() => {
    if (inFlight.current) return
    inFlight.current = true
    setFetching(true)
    async function run() {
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
        inFlight.current = false
        if (mounted.current) {
          setFetching(false)
          setLoading(false)
        }
      }
    }
    void run()
  }, [])

  // Initial fetch and one refetch per route change (declared first so it claims the
  // in-flight slot before the missing-id rule below sees it).
  useEffect(() => {
    load()
  }, [pathname, load])

  // Missing-id rule, re-evaluated whenever a fetch settles.
  useEffect(() => {
    if (!selectedScanId || loading || fetching || inFlight.current) return
    if (sessions.some(s => s.scan_id === selectedScanId)) return
    if (refetchedFor.current.has(selectedScanId)) return
    refetchedFor.current.add(selectedScanId)
    load()
  }, [selectedScanId, sessions, loading, fetching, load])

  return (
    <ScanListContext.Provider value={{ sessions, loading, error, refresh: load }}>
      {children}
    </ScanListContext.Provider>
  )
}
