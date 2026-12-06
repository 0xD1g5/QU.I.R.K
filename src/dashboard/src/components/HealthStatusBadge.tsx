import { Badge } from "@/components/ui/badge"
import type { DoctorCheck } from "@/types/api"

// Phase 251 UI-3: reuses existing colour pairs, no new one. OK is --quantum-safe, Warning is
// --status-warning / --status-warning-foreground (the Scan History MEDIUM pair; the earlier
// --ds-high pair failed AA in the light theme), Fail is --status-critical, N/A the
// Sensors Unknown pair.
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
        className="bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))] text-xs"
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
