import { useState, useEffect, useCallback, useRef } from "react"
import { fetchApi } from "@/lib/api"
import type { ServerSettingHistoryEntry, ServerSettingsPayload } from "@/types/api"

export interface UseServerSettingsResult {
  data: ServerSettingsPayload | null
  history: ServerSettingHistoryEntry[]
  loading: boolean
  /** True when the API refused with 403 admin_requires_token (D-14). */
  refused: boolean
  /** null = no error; {status: null} = network error. */
  error: { status: number | null } | null
  /** A refetch failed after a good load: data is the last good copy (UI-3). */
  refreshFailed: boolean
  /** The history request failed; `history` must not be read as empty (UI-4). */
  historyError: boolean
  refetch: () => void
}

async function isAdminTokenRefusal(resp: Response): Promise<boolean> {
  try {
    const body = await resp.json()
    return body?.detail?.code === "admin_requires_token"
  } catch {
    return false
  }
}

/**
 * Settings + change history (Phase 250 D-13/D-14). A refetch keeps the current
 * data on screen (no skeleton flash) so section drafts and status survive.
 */
export function useServerSettings(): UseServerSettingsResult {
  const [data, setData] = useState<ServerSettingsPayload | null>(null)
  const [history, setHistory] = useState<ServerSettingHistoryEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [refused, setRefused] = useState(false)
  const [error, setError] = useState<{ status: number | null } | null>(null)
  const [fetchCount, setFetchCount] = useState(0)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const [historyError, setHistoryError] = useState(false)
  const loadedOnce = useRef(false)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const resp = await fetchApi("/api/settings")
        if (!resp.ok) {
          const refusal = resp.status === 403 && (await isAdminTokenRefusal(resp))
          if (!cancelled) {
            if (loadedOnce.current && !refusal) {
              // UI-3: keep the last good data; surface a non-destructive notice.
              setRefreshFailed(true)
            } else {
              setRefused(refusal)
              setError(refusal ? null : { status: resp.status })
              setData(null)
            }
          }
          return
        }
        const json: ServerSettingsPayload = await resp.json()
        let entries: ServerSettingHistoryEntry[] | null = null
        try {
          const hresp = await fetchApi("/api/settings/history?limit=50")
          if (hresp.ok) {
            const hjson = await hresp.json()
            entries = Array.isArray(hjson?.entries) ? hjson.entries : []
          }
        } catch {
          entries = null
        }
        if (!cancelled) {
          loadedOnce.current = true
          setRefused(false)
          setError(null)
          setRefreshFailed(false)
          setData(json)
          setHistoryError(entries === null)
          if (entries !== null) setHistory(entries)
        }
      } catch {
        if (!cancelled) {
          if (loadedOnce.current) setRefreshFailed(true)
          else setError({ status: null })
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [fetchCount])

  const refetch = useCallback(() => {
    setFetchCount((c) => c + 1)
  }, [])

  return { data, history, loading, refused, error, refreshFailed, historyError, refetch }
}
