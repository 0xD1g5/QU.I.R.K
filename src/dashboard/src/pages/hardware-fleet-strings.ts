// Phase 262 D-08 — strings for the fleet-wide Hardware page and the Compare
// drift heading. These are dashboard-only: they have no Python original and are
// deliberately NOT in hardware-advisory-strings.ts, whose constants are each
// parity-pinned to a Python copy (tests/test_print_hardware_advisory_parity.py).
// Keep each string on one line in double quotes.

import type { FleetHardwareFinding } from "@/types/api"
import { EMPTY_PLACEHOLDER, formatScanDateTime } from "@/lib/datetime"

// D-08 page subtitle: the scope statement, visible text (never tooltip-only).
export const FLEET_SUBTITLE = "Fleet-wide: every device with a successful observation on record, across all scans. Not limited to the selected scan."

// D-04 / UI-SPEC S1: new device-table column header.
export const FLEET_LAST_SEEN_COLUMN = "Last seen in scan"

// D-04 / D-08: legacy rows with no scan or sensor key.
export const LAST_SEEN_UNRECORDED = "Scan not recorded (before 5.33)"

// UI-SPEC S1: cell prefix for a local-scan row.
export const LAST_SEEN_SCAN_PREFIX = "Scan"

// UI-SPEC S1: cell prefix for a --check-in partial re-probe row.
export const LAST_SEEN_CHECKIN_PREFIX = "Check-in"

// UI-SPEC S1: cell prefix for a sensor-push row.
export const LAST_SEEN_SENSOR_PREFIX = "Sensor push"

// D-08: LifecycleEventList heading on the Hardware page.
export const FLEET_LIFECYCLE_HEADING = "Fleet-wide recent lifecycle changes"

// D-08: VendorTrendList heading on the Hardware page.
export const FLEET_VENDOR_TRENDS_HEADING = "Fleet-wide vendor PQC status trends"

// D-08: Compare page drift block heading.
export const COMPARE_FLEET_DRIFT_HEADING = "Fleet-wide hardware changes between these two scans' dates"

// UI-SPEC: empty state for the fleet table.
export const FLEET_EMPTY = "No hardware devices on record — no scan or sensor push has recorded a successful hardware observation yet. Run a scan with SSH or SNMP targets to fingerprint network devices."

// UI-SPEC: error state for the fleet fetch.
export const FLEET_ERROR = "Could not load the hardware fleet. The dashboard server may be unreachable — try refreshing."

function withDate(prefix: string, value: string | null): string {
  const formatted = formatScanDateTime(value)
  // Never render a trailing placeholder ("Scan —"): drop it, keep the prefix.
  return formatted === EMPTY_PLACEHOLDER ? prefix : `${prefix} ${formatted}`
}

// UI-SPEC S1: plain-text "Last seen in scan" cell value.
export function lastSeenLabel(f: FleetHardwareFinding): string {
  switch (f.last_seen_kind) {
    case "scan":
      return withDate(LAST_SEEN_SCAN_PREFIX, f.scan_run_id)
    case "check_in":
      // 262 review WR-04: a check-in run id is naive (no offset) and would
      // parse as browser-local time; scanned_at is UTC-normalised server-side.
      return withDate(LAST_SEEN_CHECKIN_PREFIX, f.scanned_at)
    case "sensor_push":
      return withDate(LAST_SEEN_SENSOR_PREFIX, f.scanned_at)
    default:
      return LAST_SEEN_UNRECORDED
  }
}
