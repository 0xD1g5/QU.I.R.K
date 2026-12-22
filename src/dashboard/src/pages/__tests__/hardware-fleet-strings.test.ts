import { describe, it, expect } from "vitest"
import { lastSeenLabel, LAST_SEEN_UNRECORDED } from "../hardware-fleet-strings"
import { formatScanDateTime } from "@/lib/datetime"
import type { FleetHardwareFinding } from "@/types/api"

function row(over: Partial<FleetHardwareFinding>): FleetHardwareFinding {
  return {
    host: "10.0.0.1",
    port: 22,
    severity: "HIGH",
    title: "t",
    vendor: "Cisco",
    pqc_status: "unsupported",
    remediation_tier: "Tier 2",
    confidence: "high",
    fingerprint_method: "ssh_banner",
    last_seen_kind: "scan",
    scan_run_id: null,
    push_payload_id: null,
    scanned_at: null,
    ...over,
  }
}

const ISO = "2026-12-01T10:30:00Z"

describe("lastSeenLabel", () => {
  it("lastSeenLabel renders Scan with the scan date for a scan row", () => {
    const out = lastSeenLabel(row({ last_seen_kind: "scan", scan_run_id: ISO }))
    expect(out).toBe(`Scan ${formatScanDateTime(ISO)}`)
  })

  it("lastSeenLabel renders Check-in with the scanned_at date for a check-in row", () => {
    const out = lastSeenLabel(row({ last_seen_kind: "check_in", scan_run_id: ISO, scanned_at: ISO }))
    expect(out).toBe(`Check-in ${formatScanDateTime(ISO)}`)
  })

  // 262 review WR-04: a check-in run id is a NAIVE string
  // (strftime("%Y-%m-%dT%H:%M:%S"), no offset), which `new Date()` parses as
  // browser-local time. The cell must render from the UTC-normalised
  // scanned_at instead, so it never shifts by the browser's UTC offset.
  it("lastSeenLabel renders a check-in row from scanned_at, never the naive run id", () => {
    const naiveRunId = "2026-12-05T00:00:00"
    const scannedAt = "2026-12-05T00:03:00+00:00"
    const out = lastSeenLabel(row({ last_seen_kind: "check_in", scan_run_id: naiveRunId, scanned_at: scannedAt }))
    expect(out).toBe(`Check-in ${formatScanDateTime(scannedAt)}`)
    // the label does not depend on how the run id is written
    const withOffsetId = lastSeenLabel(
      row({ last_seen_kind: "check_in", scan_run_id: "2026-12-05T00:00:00+00:00", scanned_at: scannedAt }),
    )
    expect(out).toBe(withOffsetId)
  })

  it("lastSeenLabel renders Sensor push with the scanned_at date for a sensor row", () => {
    const out = lastSeenLabel(
      row({ last_seen_kind: "sensor_push", scanned_at: ISO, push_payload_id: "p1" }),
    )
    expect(out).toBe(`Sensor push ${formatScanDateTime(ISO)}`)
  })

  it("lastSeenLabel renders the legacy label for an unrecorded row", () => {
    expect(lastSeenLabel(row({ last_seen_kind: "unrecorded" }))).toBe(LAST_SEEN_UNRECORDED)
    expect(LAST_SEEN_UNRECORDED).toBe("Scan not recorded (before 5.33)")
  })

  it("lastSeenLabel drops the placeholder when the date is missing or unparseable", () => {
    expect(lastSeenLabel(row({ last_seen_kind: "scan", scan_run_id: null }))).toBe("Scan")
    expect(lastSeenLabel(row({ last_seen_kind: "check_in", scanned_at: "not-a-date" }))).toBe("Check-in")
    expect(lastSeenLabel(row({ last_seen_kind: "sensor_push", scanned_at: null }))).toBe("Sensor push")
  })
})
