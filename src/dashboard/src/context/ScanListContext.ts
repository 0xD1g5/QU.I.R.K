// Phase 269 D-13: shared /api/scans list. Context object only (react-refresh split,
// same shape as vertical-context.ts); the fetching provider is ScanListProvider.tsx.
// The default is inert so a consumer rendered without a provider never fetches.
import { createContext } from "react"
import type { ScanSession } from "@/types/api"

export interface ScanListContextValue {
  sessions: ScanSession[]
  loading: boolean
  error: string | null
  refresh: () => void
  // Phase 269 review IN-04: true while a fetch is in flight, or a selected scan id is
  // missing from the list and its one refetch has not settled yet. Optional so a
  // hand-built value (tests) need not supply it; absent reads as false.
  refreshing?: boolean
}

export const ScanListContext = createContext<ScanListContextValue>({
  sessions: [],
  loading: true,
  error: null,
  refresh: () => {},
  refreshing: false,
})
