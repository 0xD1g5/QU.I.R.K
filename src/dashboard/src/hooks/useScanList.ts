import { useContext } from "react"
import { ScanListContext } from "@/context/ScanListContext"
import type { ScanListContextValue } from "@/context/ScanListContext"

// Phase 269 D-13: reads the shared list owned by ScanListProvider (mounted in AppShell).
export type UseScanListResult = ScanListContextValue

export function useScanList(): UseScanListResult {
  return useContext(ScanListContext)
}
