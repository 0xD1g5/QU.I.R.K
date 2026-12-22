/**
 * Phase 264 (UI-SPEC S6): the Server Settings "Sensor pushes" section.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, beforeEach, vi } from "vitest"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"
import { ServerSettingsPage } from "@/pages/settings"
import { payload, history } from "./settings-fixtures"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

const KEY = "security.require_current_sensor_push"
const HELP =
  "Refuse sensor pushes and .qpush imports that do not carry the per-sensor push value, even from a sensor that has never sent one. Off by default."

const server = setupServer()
beforeAll(() => server.listen({ onUnhandledRequest: "error" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

type Over = Record<string, Record<string, unknown>>
let current: Over = {}
let dropKey = false
let puts: Array<Record<string, unknown>> = []

beforeEach(() => {
  current = {}
  dropKey = false
  puts = []
  server.use(
    http.get("/api/settings", () => {
      const p = payload(current)
      if (dropKey) p.settings = p.settings.filter((s) => s.key !== KEY)
      return HttpResponse.json(p)
    }),
    http.get("/api/settings/history", () => HttpResponse.json({ entries: history(0) })),
    http.put("/api/settings", async ({ request }) => {
      const body = (await request.json()) as { changes: Record<string, unknown> }
      puts.push(body.changes)
      for (const [k, v] of Object.entries(body.changes)) current[k] = { value: v, source: "admin" }
      return HttpResponse.json(payload(current))
    }),
  )
})

async function open() {
  render(
    <MemoryRouter>
      <ServerSettingsPage />
    </MemoryRouter>,
  )
  await screen.findByRole("heading", { level: 2, name: "Target security" })
}

describe("ServerSettingsPage Sensor pushes section", () => {
  it("renders between Target security and Remediation aliases and saves the switch", async () => {
    await open()
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)
    const i = headings.indexOf("Sensor pushes")
    expect(i).toBe(headings.indexOf("Target security") + 1)
    expect(headings[i + 1]).toBe("Remediation aliases")
    expect(screen.getByText("Controls which sensor pushes and imports this console accepts.")).toBeDefined()
    expect(screen.getByText(HELP)).toBeDefined()

    const sw = screen.getByRole("switch", { name: "Require current sensor pushes" })
    expect(sw.id).toBe("sensor-push-require")
    const save = screen.getByRole("button", { name: "Save Sensor Pushes" })
    expect(save.getAttribute("aria-disabled")).toBe("true")
    await userEvent.click(sw)
    expect(save.getAttribute("aria-disabled")).toBeNull()
    await userEvent.click(save)
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(puts[0]).toEqual({ [KEY]: true })
  })

  it("an admin value offers Clear override", async () => {
    current = { [KEY]: { value: true, source: "admin" } }
    await open()
    expect(
      screen.getByRole("button", { name: "Clear override for Require current sensor pushes" }),
    ).toBeDefined()
  })

  it("an environment value is locked with the lock copy", async () => {
    current = { [KEY]: { value: true, source: "environment", env_var: "QUIRK_REQUIRE_CURRENT_SENSOR_PUSH" } }
    await open()
    const sw = screen.getByRole("switch", { name: "Require current sensor pushes" })
    expect(sw.hasAttribute("disabled")).toBe(true)
    expect(
      screen.getByText(
        "Set by the server environment (QUIRK_REQUIRE_CURRENT_SENSOR_PUSH). Change it there. This page cannot override it.",
      ),
    ).toBeDefined()
  })

  it("renders nothing when the key is absent from the payload", async () => {
    dropKey = true
    await open()
    expect(screen.queryByRole("heading", { level: 2, name: "Sensor pushes" })).toBeNull()
    expect(screen.queryByRole("switch", { name: "Require current sensor pushes" })).toBeNull()
  })
})
