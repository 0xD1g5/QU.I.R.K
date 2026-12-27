import { useScanList } from "@/hooks/useScanList"
import { useSelectedScan } from "@/hooks/useSelectedScan"
import { Calendar, CalendarX } from "lucide-react"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { formatScanDateTime } from "@/lib/datetime"

const ERROR_LABEL = "Scan list could not be loaded"
const ERROR_TOOLTIP = "Scan list could not be loaded. Open another page or reload to retry."

export function ScanDateBadge() {
  const { sessions, loading, error, refreshing } = useScanList()
  const { selectedScanId } = useSelectedScan()

  // Transient flash prevention only — this is the ONLY state in which the badge is absent.
  // TAIL-01: unlike ScanSelector, the badge must never hide once loading resolves.
  if (loading) return null

  // The date line, from the list as last loaded. Review IN-04: a failed refresh keeps
  // it (the list is retained), and the error is shown with it, not instead of it.
  let dateLabel: string | null = null
  if (selectedScanId) {
    // Phase 269 D-12: name the scan on screen, not the newest one.
    const selected = sessions.find(s => s.scan_id === selectedScanId)
    if (selected) dateLabel = `Viewing scan: ${formatScanDateTime(selected.scanned_at)}`
    // IN-04: the list is still being refetched to find this id; not yet "unavailable".
    else if (refreshing) dateLabel = "Viewing scan: loading date"
    else if (!error || sessions.length > 0) dateLabel = "Viewing scan: date unavailable"
  } else {
    // 237 D-17: a running or incomplete scan is never "the latest scan".
    const latest = sessions.find(s => !s.status || s.status === "complete")
    if (latest) dateLabel = `Latest scan: ${formatScanDateTime(latest.scanned_at)}`
    // Phase 269 D-14: "No scan yet" only after a successful load, never with an error.
    else if (!error) dateLabel = "No scan yet"
  }

  const tooltip = error
    ? (dateLabel ? `${ERROR_TOOLTIP} ${dateLabel}` : ERROR_TOOLTIP)
    : (dateLabel ?? "")
  const Icon = error ? CalendarX : Calendar

  return (
    <div className="px-2 py-3 border-t border-border" role="status">
      {/* Expanded (lg+): full text row. Phase 269 D-14: a failed list is never "No scan yet". */}
      {error && <p className="hidden lg:block text-xs text-destructive px-1">{ERROR_LABEL}</p>}
      {dateLabel && <p className="hidden lg:block text-xs text-muted-foreground px-1">{dateLabel}</p>}
      {/* Collapsed (<lg): icon-only + tooltip, mirrors every other sidebar row's degrade pattern */}
      <Tooltip>
        <TooltipTrigger asChild>
          <div className="lg:hidden flex justify-center">
            <Icon className={`h-5 w-5 ${error ? "text-destructive" : "text-muted-foreground"}`} aria-hidden="true" />
          </div>
        </TooltipTrigger>
        <TooltipContent side="right" className="lg:hidden">{tooltip}</TooltipContent>
      </Tooltip>
    </div>
  )
}
