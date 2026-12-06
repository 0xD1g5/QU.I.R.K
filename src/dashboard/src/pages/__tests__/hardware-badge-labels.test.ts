import { describe, it, expect } from "vitest"
import { snmpLabel } from "../hardware-badge-labels"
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
