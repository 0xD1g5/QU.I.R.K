import { describe, it, expect } from "vitest"
import {
  CVE_NO_MATCH_TEXT,
  CVE_NOT_COMPARED_TEXT,
  cveNoMatchText,
  probeStateLabel,
  snmpLabel,
} from "../hardware-badge-labels"
import type { HardwareFinding } from "@/types/api"

const f = (v: string | null) => ({ snmp_version: v }) as HardwareFinding

describe("snmpLabel", () => {
  it("labels v3 auth+priv as v3 auth+priv", () => {
    expect(snmpLabel(f("v3 auth+priv"))).toBe("v3 auth+priv")
  })
  it("labels v3 authNoPriv as v3 authNoPriv", () => {
    expect(snmpLabel(f("v3 authNoPriv"))).toBe("v3 authNoPriv")
  })
  it("labels v3 noAuthNoPriv as v3 noAuthNoPriv", () => {
    expect(snmpLabel(f("v3 noAuthNoPriv"))).toBe("v3 noAuthNoPriv")
  })
  it("labels v2c as v2c", () => {
    expect(snmpLabel(f("v2c"))).toBe("v2c")
  })
  it("labels v3-failed-fell-back as v3 failed to v2c", () => {
    expect(snmpLabel(f("v3-failed-fell-back"))).toBe("v3 failed → v2c")
  })
  it("labels v3-protocol-mismatch as itself", () => {
    expect(snmpLabel(f("v3-protocol-mismatch"))).toBe("v3-protocol-mismatch")
  })
  it("labels none as No SNMP", () => {
    expect(snmpLabel(f("none"))).toBe("No SNMP")
  })
  it("renders an em dash for a null snmp_version", () => {
    expect(snmpLabel(f(null))).toBe("—")
  })
})

// Phase 253 D-03 / A-05 — the scanner's second abort state must read "Probe
// aborted" on the dashboard exactly as it does in the HTML/DOCX reports
// (tests/test_hardware_state_label_parity.py pins the TS/Python agreement).
describe("probeStateLabel", () => {
  it("labels aborted_error_response as Probe aborted", () => {
    expect(probeStateLabel("aborted_error_response", "Modbus")).toBe("Probe aborted")
  })
  it("labels aborted_anomalous_response as Probe aborted", () => {
    expect(probeStateLabel("aborted_anomalous_response", "Modbus")).toBe("Probe aborted")
  })
  it("returns an unknown probe state raw", () => {
    expect(probeStateLabel("some_future_state", "Modbus")).toBe("some_future_state")
  })
})

// Phase 253 D-02 — the CVE cell's lookup-ran-and-found-nothing text.
describe("CVE_NO_MATCH_TEXT", () => {
  it("exports the curated-catalog no-match text", () => {
    expect(CVE_NO_MATCH_TEXT).toBe("no CVE match in curated catalog")
  })
})

// 259 review WR-05 — a version that could not be compared is not "no match".
describe("cveNoMatchText", () => {
  const nc = (n: number | null | undefined) => ({ cve_not_compared: n }) as HardwareFinding
  it("returns the not-compared text when any entry was not compared", () => {
    expect(CVE_NOT_COMPARED_TEXT).toBe("version not compared with curated catalog")
    expect(cveNoMatchText(nc(2))).toBe(CVE_NOT_COMPARED_TEXT)
  })
  it("returns the no-match text when every entry was compared", () => {
    expect(cveNoMatchText(nc(0))).toBe(CVE_NO_MATCH_TEXT)
    expect(cveNoMatchText(nc(null))).toBe(CVE_NO_MATCH_TEXT)
    expect(cveNoMatchText(nc(undefined))).toBe(CVE_NO_MATCH_TEXT)
  })
})
