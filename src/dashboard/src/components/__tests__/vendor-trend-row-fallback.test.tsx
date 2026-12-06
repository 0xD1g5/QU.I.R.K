import { describe, it, expect, afterEach } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"
import { VendorTrendRow } from "../VendorTrendRow"
import type { VendorPqcTrendEventItem } from "@/types/api"

// 253-REVIEW WR-01 — VendorTrendRow's meta lookup is a plain object, so an event_type that names an
// Object.prototype member ("constructor", "toString") used to resolve to the inherited function,
// skip the `??` fallback, and throw when rendering the icon. It must fall back to the raw text.

afterEach(() => {
  cleanup()
})

describe("VendorTrendRow — unknown event_type fallback", () => {
  it("falls back for event_type values that are Object.prototype keys", () => {
    for (const eventType of ["constructor", "toString"]) {
      const event: VendorPqcTrendEventItem = {
        vendor: "Juniper",
        event_type: eventType,
        old_value: "partial",
        new_value: "available",
        detected_at: "2026-11-30T12:00:00Z",
        confirmed_at: null,
      }
      render(<VendorTrendRow event={event} />)
      expect(screen.getByText(eventType)).toBeInTheDocument()
      expect(screen.getByText("Juniper")).toBeInTheDocument()
      cleanup()
    }
  })
})
