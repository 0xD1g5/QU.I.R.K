import { Badge } from "@/components/ui/badge"
import type { DoctorCheck } from "@/types/api"

// Phase 251 UI-3: reuses the existing Sensors Current/Stale, CBOM Vulnerable and
// Sensors Unknown pairs. No new colour pair.
export function HealthStatusBadge({ status }: { status: DoctorCheck["status"] }) {
  if (status === "ok") {
    return (
      <Badge
        className="bg-[hsl(var(--quantum-safe))] text-[hsl(var(--quantum-safe-foreground))] text-xs"
        aria-label="status: OK"
      >
        OK
      </Badge>
    )
  }
  if (status === "warn") {
    return (
      <Badge
        className="bg-[var(--ds-high-dim)] text-[var(--ds-high)] border border-[var(--ds-high-bdr)] text-xs"
        aria-label="status: Warning"
      >
        Warning
      </Badge>
    )
  }
  if (status === "fail") {
    return (
      <Badge className="bg-[hsl(var(--status-critical))] text-white text-xs" aria-label="status: Failed">
        Failed
      </Badge>
    )
  }
  return (
    <Badge variant="secondary" className="text-xs" aria-label="status: Not applicable">
      Not applicable
    </Badge>
  )
}
