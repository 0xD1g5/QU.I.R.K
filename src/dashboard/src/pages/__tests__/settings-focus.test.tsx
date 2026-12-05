/**
 * Phase 250 UI review fixes (UI-2): focus survives a save and a Clear override,
 * and clearing one override does not discard unsaved edits to other keys.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, beforeEach, vi } from "vitest"
import { render, screen, within, waitFor, fireEvent } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"
import { ServerSettingsPage } from "@/pages/settings"
import { payload, history } from "./settings-fixtures"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

const server = setupServer()
beforeAll(() => server.listen({ onUnhandledRequest: "error" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

type Over = Record<string, Record<string, unknown>>
let current: Over = {}

beforeEach(() => {
  current = {}
  server.use(
    http.get("/api/settings", () => HttpResponse.json(payload(current))),
    http.get("/api/settings/history", () => HttpResponse.json({ entries: history() })),
    http.put("/api/settings", async ({ request }) => {
      const body = (await request.json()) as { changes: Record<string, unknown> }
      for (const [k, v] of Object.entries(body.changes)) current[k] = { value: v, source: "admin" }
      return HttpResponse.json(payload(current))
    }),
    http.delete("/api/settings/:key", ({ params }) => {
      current[String(params.key)] = { source: "default", value: false }
      return new HttpResponse(null, { status: 204 })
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

describe("Server Settings focus and drafts (UI-2)", () => {
  it("focus stays on the section save button after a successful save", async () => {
    await open()
    fireEvent.change(screen.getByLabelText("Hardware history (days)"), { target: { value: "90" } })
    const save = screen.getByRole("button", { name: "Save Retention" })
    await userEvent.click(save)
    await screen.findByText("Saved.")
    const after = screen.getByRole("button", { name: "Save Retention" })
    expect(document.activeElement).toBe(after)
    // not actionable again until the section changes
    expect(after.getAttribute("aria-disabled")).toBe("true")
  })

  it("a not-dirty save button is aria-disabled and does not save", async () => {
    await open()
    const save = screen.getByRole("button", { name: "Save Target Security" })
    expect(save.getAttribute("aria-disabled")).toBe("true")
    await userEvent.click(save)
    expect(screen.queryByText("Saved.")).toBeNull()
  })

  it("focus lands on the section heading after Clear override", async () => {
    await open()
    await userEvent.click(screen.getByRole("button", { name: "Clear override for Trusted targets" }))
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Clear Override" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    await waitFor(() => expect(screen.queryByRole("button", { name: "Clear override for Trusted targets" })).toBeNull())
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 2, name: "Target security" }))
  })

  it("Clear override keeps unsaved edits to other keys in the same card", async () => {
    await open()
    const cleartext = screen.getByRole("switch", { name: /allow cleartext broker probes/i })
    await userEvent.click(cleartext)
    expect(cleartext.getAttribute("aria-checked")).toBe("true")
    await userEvent.click(screen.getByRole("button", { name: "Clear override for Trusted targets" }))
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Clear Override" }))
    await waitFor(() => expect(screen.queryByRole("button", { name: "Clear override for Trusted targets" })).toBeNull())
    expect(screen.getByRole("switch", { name: /allow cleartext broker probes/i }).getAttribute("aria-checked")).toBe("true")
  })
})
