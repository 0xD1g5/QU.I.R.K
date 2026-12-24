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
}

export const ScanListContext = createContext<ScanListContextValue>({
  sessions: [],
  loading: true,
  error: null,
  refresh: () => {},
})
