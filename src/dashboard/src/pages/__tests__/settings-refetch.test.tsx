/**
 * Phase 250 UI review fixes (UI-3, UI-4): a failed refetch keeps the page, and a
 * failed history fetch is never shown as an empty history.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, waitFor, fireEvent } from "@testing-library/react"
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

async function open() {
  render(
    <MemoryRouter>
      <ServerSettingsPage />
    </MemoryRouter>,
  )
  await screen.findByRole("heading", { level: 2, name: "Target security" })
}

function failingRefetch(mode: "http" | "network") {
  let gets = 0
  server.use(
    http.get("/api/settings", () => {
      gets += 1
      if (gets === 1) return HttpResponse.json(payload())
      return mode === "http" ? HttpResponse.json({}, { status: 500 }) : HttpResponse.error()
    }),
    http.get("/api/settings/history", () => HttpResponse.json({ entries: history() })),
    http.put("/api/settings", () => HttpResponse.json(payload())),
  )
}

describe("Server Settings refetch and history failures", () => {
  for (const mode of ["http", "network"] as const) {
    it(`UI-3: a failed refetch (${mode}) keeps the page, drafts and shows a banner`, async () => {
      failingRefetch(mode)
      await open()
      // unsaved edit in another section
      await userEvent.click(screen.getByRole("switch", { name: /allow cleartext broker probes/i }))
      fireEvent.change(screen.getByLabelText("Hardware history (days)"), { target: { value: "90" } })
      await userEvent.click(screen.getByRole("button", { name: "Save Retention" }))
      const banner = await screen.findByText(/could not refresh/i)
      expect(banner).toBeDefined()
      expect(screen.queryByText(/Server settings could not be loaded/)).toBeNull()
      expect(screen.getByRole("heading", { level: 2, name: "Target security" })).toBeDefined()
      expect(
        screen.getByRole("switch", { name: /allow cleartext broker probes/i }).getAttribute("aria-checked"),
      ).toBe("true")
    })
  }

  it("UI-4: a failed history fetch shows an error, never 'No changes yet.'", async () => {
    server.use(
      http.get("/api/settings", () => HttpResponse.json(payload())),
      http.get("/api/settings/history", () => HttpResponse.json({}, { status: 500 })),
    )
    await open()
    expect(await screen.findByText("Change history could not be loaded.")).toBeDefined()
    expect(screen.queryByText(/No changes yet/)).toBeNull()
  })

  it("UI-4: a network failure on history shows the same error", async () => {
    server.use(
      http.get("/api/settings", () => HttpResponse.json(payload())),
      http.get("/api/settings/history", () => HttpResponse.error()),
    )
    await open()
    await waitFor(() => expect(screen.getByText("Change history could not be loaded.")).toBeDefined())
    expect(screen.queryByText(/No changes yet/)).toBeNull()
  })
})
