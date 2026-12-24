import { useState, useEffect } from "react"
import type { CompareResponse } from "@/types/api"
import { fetchApi } from "@/lib/api"
import { coerceErrorDetail } from "@/pages/executive-utils"

function isObject(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x)
}

/** Phase 268 D-11: shape guard so a malformed body never reaches the page. */
export function isCompareResponse(x: unknown): x is CompareResponse {
  if (!isObject(x)) return false
  for (const side of [x.scan_a, x.scan_b]) {
    if (!isObject(side) || typeof side.scanned_at !== "string") return false
    if (!isObject(side.subscores)) return false
  }
  return (
    isObject(x.subscore_deltas) &&
    Array.isArray(x.hardware_drift) &&
    Array.isArray(x.added_findings) &&
    Array.isArray(x.removed_findings) &&
    Array.isArray(x.changed_endpoints) &&
    Array.isArray(x.endpoints_only_in_a) &&
    Array.isArray(x.endpoints_only_in_b)
  )
}

/**
 * Phase 268 IN-02: fail closed on a status this build does not know. An absent status
 * (an older server) is left alone; anything other than "complete" or "running" becomes
 * "incomplete" so the page withholds numbers and never words it as "still running".
 */
export function normaliseCompareStatus(body: CompareResponse): CompareResponse {
  const norm = <T extends { status?: unknown }>(side: T): T => {
    const s = side.status
    if (s === undefined || s === "complete" || s === "running") return side
    return { ...side, status: "incomplete" }
  }
  return { ...body, scan_a: norm(body.scan_a), scan_b: norm(body.scan_b) }
}

interface UseCompareDataResult {
  data: CompareResponse | null
  loading: boolean
  error: string | null
}

export function useCompareData(
  scanA: string | null,
  scanB: string | null,
): UseCompareDataResult {
  const [data, setData] = useState<CompareResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!scanA || !scanB) return
    let cancelled = false
    setData(null)
    setLoading(true)
    setError(null)

    async function fetchCompare() {
      try {
        const resp = await fetchApi(
          `/api/compare?a=${encodeURIComponent(scanA!)}&b=${encodeURIComponent(scanB!)}`,
        )
        if (!resp.ok) {
          if (!cancelled) {
            if (resp.status === 401) { if (!cancelled) setError("Authentication required"); return }
            if (resp.status === 403) { if (!cancelled) setError("Request blocked"); return }
            if (resp.status === 429) {
              const retryAfter = resp.headers.get("Retry-After") ?? "60"
              if (!cancelled) setError(`Too many requests. Wait ${retryAfter} seconds and try again.`)
              return
            }
            if (resp.status === 400) {
              const body = await resp.json().catch(() => ({}))
              if (!cancelled) setError(coerceErrorDetail(body))
              return
            }
            if (!cancelled) setError(`API error: ${resp.status} ${resp.statusText}`)
          }
          return
        }
        const json: unknown = await resp.json()
        if (!isCompareResponse(json)) {
          if (!cancelled) setError("malformed")
          return
        }
        if (!cancelled) setData(normaliseCompareStatus(json))
      } catch (err) {
        if (!cancelled)
          setError(err instanceof Error ? err.message : "Failed to load comparison")
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    fetchCompare()
    return () => { cancelled = true }
  }, [scanA, scanB])

  return { data, loading, error }
}
