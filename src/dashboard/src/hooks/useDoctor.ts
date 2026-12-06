import { useState, useEffect, useCallback, useRef } from "react"
import { fetchApi } from "@/lib/api"
import type { DoctorResponse } from "@/types/api"

export interface UseDoctorResult {
  data: DoctorResponse | null
  /** First load in flight (no results yet). */
  loading: boolean
  /** Any request in flight, including a re-run with results on screen. */
  running: boolean
  /** First-load failure. null = none; {status: null} = network error. */
  error: { status: number | null } | null
  /** A re-run failed after a good load: data is the last good copy. */
  refreshFailed: boolean
  /** HTTP status of the failed re-run (null = network error). */
  refreshStatus: number | null
  /** Bumps on every first-load failure so a repeat failure can re-mount (re-announce) its alert. */
  errorSeq: number
  refetch: () => void
}

/**
 * Doctor checks (Phase 251 D-15). Runs on mount and on refetch() only: the
 * endpoint runs every check server-side (about 5 s), so it is never polled.
 * A failed re-run keeps the last good data.
 */
export function useDoctor(): UseDoctorResult {
  const [data, setData] = useState<DoctorResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(true)
  const [error, setError] = useState<{ status: number | null } | null>(null)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const [refreshStatus, setRefreshStatus] = useState<number | null>(null)
  const [fetchCount, setFetchCount] = useState(0)
  const [errorSeq, setErrorSeq] = useState(0)
  const loadedOnce = useRef(false)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const resp = await fetchApi("/api/doctor")
        if (!resp.ok) {
          if (!cancelled) {
            if (loadedOnce.current) {
              setRefreshFailed(true)
              setRefreshStatus(resp.status)
            } else {
              setError({ status: resp.status })
              setErrorSeq((n) => n + 1)
            }
          }
          return
        }
        const json: DoctorResponse = await resp.json()
        if (!cancelled) {
          loadedOnce.current = true
          setError(null)
          setRefreshFailed(false)
          setRefreshStatus(null)
          setData(json)
        }
      } catch {
        if (!cancelled) {
          if (loadedOnce.current) {
            setRefreshFailed(true)
            setRefreshStatus(null)
          } else {
            setError({ status: null })
            setErrorSeq((n) => n + 1)
          }
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
          setRunning(false)
        }
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [fetchCount])

  const refetch = useCallback(() => {
    setRunning(true)
    setFetchCount((c) => c + 1)
  }, [])

  return { data, loading, running, error, refreshFailed, refreshStatus, errorSeq, refetch }
}
