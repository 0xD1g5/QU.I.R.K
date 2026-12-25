import { useState, useEffect, useCallback } from "react"
import type { FindingStoryline } from "@/types/api"
import { fetchApi } from "@/lib/api"
import { useSelectedScan } from "@/hooks/useSelectedScan"

interface FindingStorylineTarget {
  finding_key: string
}

interface UseFindingStorylineResult {
  data: FindingStoryline | null
  loading: boolean
  error: string | null
  retry: () => void
}

// Phase 202-02 / STORY-01 / D-02, D-06, D-07; Phase 272 D-09 — lazy per-finding
// storyline fetch. Mirrors useHardwareDrift's idiom (cancelled flag,
// synchronous pre-await state resets, finally { setLoading(false) }), with two
// deliberate differences:
//
//   - The fetch key is the finding's `finding_key` (Phase 272 D-09): every
//     derived finding carries one, so no finding is unreachable and no title or
//     segment is sent. Effect deps are keyed on finding?.finding_key.
//     Only "no finding selected" issues no request.
//   - Error is a single fixed operator-facing string for every failure
//     cause (D-07, UI-SPEC Copywriting Contract) and is representationally
//     distinct from absence: a failed fetch NEVER leaves data as a
//     null-filled FindingStoryline — data stays null and error is set.
//     (A 401 is not special-cased here: the whole dashboard is auth-gated
//     and the app's auth layer already handles the unauthenticated case
//     globally via fetchApi's _onUnauthorized hook.)
//
// Phase 264 D-13: the request carries the dashboard's selected scan
// (`scan_id`, omitted when null = latest), the same selection useScanData
// sends for the roadmap, so the drawer's score lift is computed over the same
// scan as the roadmap's. A selection change re-fetches.
export function useFindingStoryline(
  finding: FindingStorylineTarget | null,
): UseFindingStorylineResult {
  const [data, setData] = useState<FindingStoryline | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)
  const { selectedScanId } = useSelectedScan()

  const retry = useCallback(() => {
    setNonce((n) => n + 1)
  }, [])

  useEffect(() => {
    // No finding selected: issue no request at all.
    if (finding == null) {
      setData(null)
      setLoading(false)
      setError(null)
      return
    }

    const { finding_key } = finding
    let cancelled = false

    setData(null)
    setLoading(true)
    setError(null)

    async function fetchStoryline() {
      try {
        const scanParam =
          selectedScanId != null ? `?scan_id=${encodeURIComponent(selectedScanId)}` : ""
        const resp = await fetchApi(
          `/api/findings/by-key/${encodeURIComponent(finding_key)}/storyline${scanParam}`,
        )
        if (!resp.ok) {
          if (!cancelled) {
            setError("Could not load the storyline for this finding.")
          }
          return
        }
        const json: FindingStoryline = await resp.json()
        if (!cancelled) {
          setData(json)
        }
      } catch {
        if (!cancelled) {
          setError("Could not load the storyline for this finding.")
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    fetchStoryline()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finding?.finding_key, selectedScanId, nonce])

  return { data, loading, error, retry }
}
