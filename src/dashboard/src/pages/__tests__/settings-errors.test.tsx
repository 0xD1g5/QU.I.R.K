/**
 * Phase 250 UI review fixes (UI-5): per-row alias 422s, server errors in the
 * destructive token, and honest network-failure copy.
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

function serve(put: () => Response) {
  server.use(
    http.get("/api/settings", () => HttpResponse.json(payload())),
    http.get("/api/settings/history", () => HttpResponse.json({ entries: history() })),
    http.put("/api/settings", () => put()),
  )
}

async function open() {
  render(
    <MemoryRouter>
      <ServerSettingsPage />
    </MemoryRouter>,
  )
  await screen.findByRole("heading", { level: 2, name: "Target security" })
}

async function addAlias(old: string, cur: string) {
  await userEvent.click(screen.getByRole("button", { name: "Add alias" }))
  await userEvent.type(screen.getByRole("textbox", { name: "Old host, row 2" }), old)
  await userEvent.type(screen.getByRole("textbox", { name: "Current host, row 2" }), cur)
}

describe("Server Settings error placement (UI-5)", () => {
  it("a 422 naming an alias entry renders under that row and focuses it", async () => {
    serve(() =>
      HttpResponse.json(
        { detail: "remediation_aliases: 'a.example' -> 'old.corp.example' ignored because 'old.corp.example' is itself an alias key (chains are not followed)" },
        { status: 422 },
      ),
    )
    await open()
    await addAlias("a.example", "old.corp.example")
    await userEvent.click(screen.getByRole("button", { name: "Save Aliases" }))
    const row2 = screen.getByRole("textbox", { name: "Old host, row 2" })
    const err = await screen.findByText(/is itself an alias key/)
    expect(err.className).toContain("text-destructive")
    expect(row2.getAttribute("aria-invalid")).toBe("true")
    expect(document.getElementById(row2.getAttribute("aria-describedby")!.split(" ").pop()!)).toBe(err)
    expect(screen.queryByRole("alert")).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(row2))
    // the other row is untouched
    expect(screen.getByRole("textbox", { name: "Old host, row 1" }).getAttribute("aria-invalid")).toBeNull()
  })

  it("a 422 that names no row falls back to the section banner", async () => {
    serve(() =>
      HttpResponse.json(
        { detail: "remediation_aliases: has entries that are ignored (self-map, chain or cycle)" },
        { status: 422 },
      ),
    )
    await open()
    await addAlias("a.example", "b.example")
    await userEvent.click(screen.getByRole("button", { name: "Save Aliases" }))
    expect((await screen.findByRole("alert")).textContent).toContain("Remediation aliases was not saved")
  })

  it("a server 422 on a notification env name renders in the destructive token", async () => {
    serve(() =>
      HttpResponse.json(
        { detail: "notifications.slack.slack_webhook_env: the name must start with QUIRK_NOTIFY_" },
        { status: 422 },
      ),
    )
    await open()
    await userEvent.click(screen.getByRole("switch", { name: "Slack" }))
    await userEvent.type(screen.getByRole("textbox", { name: /webhook url env var/i }), "QUIRK_NOTIFY_X")
    await userEvent.click(screen.getByRole("button", { name: "Save Notifications" }))
    const err = await screen.findByText("the name must start with QUIRK_NOTIFY_")
    expect(err.className).toContain("text-destructive")
    expect(err.className).not.toContain("ds-high")
  })

  it("a network failure does not tell the operator to fix a value", async () => {
    serve(() => HttpResponse.error())
    await open()
    fireEvent.change(screen.getByLabelText("Hardware history (days)"), { target: { value: "90" } })
    await userEvent.click(screen.getByRole("button", { name: "Save Retention" }))
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(
      "Hardware data retention was not saved. Could not reach the server. Try again.",
    )
    expect(alert.textContent).not.toContain("Fix the value")
  })
})
