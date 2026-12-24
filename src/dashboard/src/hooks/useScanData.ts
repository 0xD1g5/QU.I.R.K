import { useState, useEffect } from "react"
import type { ScanLatestResponse } from "@/types/api"
import { useSelectedScan } from "@/hooks/useSelectedScan"
import { fetchApi } from "@/lib/api"

interface UseScanDataResult {
  data: ScanLatestResponse | null
  loading: boolean
  error: string | null
  // Phase 268 D-06: HTTP status of a failed load, 0 for a network/JS failure, null otherwise.
  errorStatus: number | null
}

// 261120: /print passes the scan named in its URL so its first fetch targets that scan;
// every dashboard page omits it and follows the context selection.
export function useScanData(scanIdOverride?: string | null): UseScanDataResult {
  const { selectedScanId: contextScanId } = useSelectedScan()
  const selectedScanId = scanIdOverride ?? contextScanId
  const [data, setData] = useState<ScanLatestResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [errorStatus, setErrorStatus] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false

    // BR-04 (D-02): clear stale data synchronously before initiating new fetch.
    // These setters run BEFORE any await so no !cancelled guard is needed.
    setData(null)
    setLoading(true)
    setError(null)
    setErrorStatus(null)

    // D-29 (IN-07): hoist URL out of try-block so it is in scope for both
    // the non-ok error path and the catch handler — operators see which
    // endpoint failed (RESEARCH Pitfall 8).
    const url = selectedScanId
      ? `/api/scan/latest?scan_id=${encodeURIComponent(selectedScanId)}`
      : "/api/scan/latest"

    async function fetchData() {
      try {
        const resp = await fetchApi(url)
        if (!resp.ok) {
          if (!cancelled) {
            setErrorStatus(resp.status)
            if (resp.status === 401) {
              setError("Authentication required")
              return
            }
            if (resp.status === 403) {
              setError("Request blocked")
              return
            }
            if (resp.status === 429) {
              const retryAfter = resp.headers.get("Retry-After") ?? "60"
              setError(`Too many requests. Wait ${retryAfter} seconds and try again.`)
              return
            }
            if (resp.status === 404) {
              setError(selectedScanId
                ? "Scan completed but no TLS/crypto endpoints were discovered. Try a target with HTTPS or SSH exposed (e.g. a domain name or known HTTPS server)."
                : "No scan data available. Run a scan first.")
            } else {
              setError(`Failed to fetch ${url}: ${resp.status} ${resp.statusText}`)
            }
          }
          return
        }
        const json: ScanLatestResponse = await resp.json()
        if (!cancelled) {
          setData(json)
        }
      } catch (err) {
        if (!cancelled) {
          setErrorStatus(0)
          setError(
            `Failed to fetch ${url}: ${err instanceof Error ? err.message : String(err)}`,
          )
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    fetchData()
    return () => {
      cancelled = true
    }
  }, [selectedScanId])

  return { data, loading, error, errorStatus }
}
