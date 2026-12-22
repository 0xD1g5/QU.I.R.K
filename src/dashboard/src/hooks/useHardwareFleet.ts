import { useState, useEffect } from "react"
import type { FleetHardwareResponse } from "@/types/api"
import { fetchApi } from "@/lib/api"
import { FLEET_ERROR } from "@/pages/hardware-fleet-strings"

interface UseHardwareFleetResult {
  data: FleetHardwareResponse | null
  loading: boolean
  error: string | null
}

// Phase 262 D-07 — fetches GET /api/hardware/fleet (fleet-wide, not scan-scoped), following the
// useScanData fetch idiom (cancelled flag, synchronous pre-await state
// resets, hoisted url, per-status error copy).
export function useHardwareFleet(): UseHardwareFleetResult {
  const [data, setData] = useState<FleetHardwareResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    setData(null)
    setLoading(true)
    setError(null)

    const url = "/api/hardware/fleet"

    async function fetchData() {
      try {
        const resp = await fetchApi(url)
        if (!resp.ok) {
          if (!cancelled) {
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
            setError(FLEET_ERROR)
          }
          return
        }
        const json: FleetHardwareResponse = await resp.json()
        if (!cancelled) {
          setData(json)
        }
      } catch {
        if (!cancelled) {
          setError(FLEET_ERROR)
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
  }, [])

  return { data, loading, error }
}
