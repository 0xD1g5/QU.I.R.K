import { useScanList } from "@/hooks/useScanList"
import { useSelectedScan } from "@/hooks/useSelectedScan"
import { Calendar, CalendarX } from "lucide-react"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { formatScanDateTime } from "@/lib/datetime"

const ERROR_LABEL = "Scan list could not be loaded"
const ERROR_TOOLTIP = "Scan list could not be loaded. Open another page or reload to retry."

export function ScanDateBadge() {
  const { sessions, loading, error } = useScanList()
  const { selectedScanId } = useSelectedScan()

  // Transient flash prevention only — this is the ONLY state in which the badge is absent.
  // TAIL-01: unlike ScanSelector, the badge must never hide once loading resolves.
  if (loading) return null

  let label: string
  let tooltip: string
  if (error) {
    // Phase 269 D-14: a failed list is never "No scan yet".
    label = ERROR_LABEL
    tooltip = ERROR_TOOLTIP
  } else if (selectedScanId) {
    // Phase 269 D-12: name the scan on screen, not the newest one.
    const selected = sessions.find(s => s.scan_id === selectedScanId)
    label = selected
      ? `Viewing scan: ${formatScanDateTime(selected.scanned_at)}`
      : "Viewing scan: date unavailable"
    tooltip = label
  } else {
    // 237 D-17: a running or incomplete scan is never "the latest scan".
    const latest = sessions.find(s => !s.status || s.status === "complete")
    label = latest ? `Latest scan: ${formatScanDateTime(latest.scanned_at)}` : "No scan yet"
    tooltip = label
  }

  const textClass = error ? "text-destructive" : "text-muted-foreground"
  const Icon = error ? CalendarX : Calendar

  return (
    <div className="px-2 py-3 border-t border-border" role="status">
      {/* Expanded (lg+): full text row */}
      <p className={`hidden lg:block text-xs ${textClass} px-1`}>{label}</p>
      {/* Collapsed (<lg): icon-only + tooltip, mirrors every other sidebar row's degrade pattern */}
      <Tooltip>
        <TooltipTrigger asChild>
          <div className="lg:hidden flex justify-center">
            <Icon className={`h-5 w-5 ${textClass}`} aria-hidden="true" />
          </div>
        </TooltipTrigger>
        <TooltipContent side="right" className="lg:hidden">{tooltip}</TooltipContent>
      </Tooltip>
    </div>
  )
}
