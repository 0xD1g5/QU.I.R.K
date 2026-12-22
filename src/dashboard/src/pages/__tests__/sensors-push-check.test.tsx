/**
 * Phase 264 (UI-SPEC S5): the Sensors table's "Push check" column.
 */
import { describe, it, expect, vi } from "vitest"
import { render, screen } from "@testing-library/react"

vi.mock("@/hooks/useSensorRegistry", () => ({
  useSensorRegistry: vi.fn(),
}))

import { useSensorRegistry } from "@/hooks/useSensorRegistry"
import { SensorsPage } from "@/pages/sensors"

const mockUseSensorRegistry = useSensorRegistry as ReturnType<typeof vi.fn>

const TITLE = "This sensor has not yet sent a verified push. Upgrade it and set console_api_token."

function sensor(id: string, legacy: boolean | undefined) {
  return {
    sensor_id: id,
    segment: "dmz",
    sensor_version: "1.0.0",
    last_push_at: null,
    status: "current" as const,
    ...(legacy === undefined ? {} : { legacy_input_accepted: legacy }),
  }
}

describe("SensorsPage Push check column", () => {
  it("shows Verified and Not yet verified badges in a last Push check column", () => {
    mockUseSensorRegistry.mockReturnValue({
      sensors: [sensor("sensor-new", false), sensor("sensor-old", true), sensor("sensor-absent", undefined)],
      loading: false,
      error: null,
    })
    render(<SensorsPage />)

    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent)
    expect(headers[headers.length - 1]).toBe("Push check")

    const verified = screen.getByLabelText("push check: Verified")
    expect(verified.textContent).toBe("Verified")
    expect(verified.hasAttribute("title")).toBe(false)

    const pending = screen.getAllByLabelText("push check: Not yet verified")
    // true and absent both render the conservative state
    expect(pending.length).toBe(2)
    for (const el of pending) {
      expect(el.textContent).toBe("Not yet verified")
      expect(el.getAttribute("title")).toBe(TITLE)
    }
  })
})
