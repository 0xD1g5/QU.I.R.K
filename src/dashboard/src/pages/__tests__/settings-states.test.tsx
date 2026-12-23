/**
 * Phase 250 Plan 14 (ADMIN-04; D-13, D-14, UI-8, UI-9) - Server Settings page states.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, within, waitFor } from "@testing-library/react"
import { http, HttpResponse, delay } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"
import pageSource from "@/pages/settings.tsx?raw"
import hookSource from "@/hooks/useServerSettings.ts?raw"
import sidebarSource from "@/components/sidebar.tsx?raw"
import { ServerSettingsPage } from "@/pages/settings"
import { payload, history } from "./settings-fixtures"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

const server = setupServer()
beforeAll(() => server.listen({ onUnhandledRequest: "error" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderPage() {
  return render(
    <MemoryRouter>
      <ServerSettingsPage />
    </MemoryRouter>,
  )
}

function ready(entries = history()) {
  server.use(
    http.get("/api/settings", () => HttpResponse.json(payload())),
    http.get("/api/settings/history", () => HttpResponse.json({ entries })),
  )
}

describe("ServerSettingsPage states", () => {
  it("shows the refusal card when no API token is configured", async () => {
    server.use(
      http.get("/api/settings", () =>
        HttpResponse.json(
          { detail: { code: "admin_requires_token", message: "x" } },
          { status: 403 },
        ),
      ),
    )
    renderPage()
    expect(await screen.findByText("Server settings are turned off")).toBeDefined()
    const code = screen.getByText("QUIRK_API_TOKEN")
    expect(code.className).toContain("font-mono")
    expect(screen.queryAllByRole("textbox")).toHaveLength(0)
    expect(screen.queryAllByRole("switch")).toHaveLength(0)
    expect(screen.queryAllByRole("spinbutton")).toHaveLength(0)
  })

  it("shows the loading skeleton", async () => {
    server.use(
      http.get("/api/settings", async () => {
        await delay("infinite")
        return HttpResponse.json(payload())
      }),
    )
    renderPage()
    const status = await screen.findByRole("status", { name: "Loading server settings" })
    expect(status).toBeDefined()
  })

  it("shows the load error with the HTTP status", async () => {
    server.use(http.get("/api/settings", () => HttpResponse.json({}, { status: 500 })))
    renderPage()
    expect(
      await screen.findByText(
        "Server settings could not be loaded (HTTP 500). Check that the dashboard API is reachable, then reload the page.",
      ),
    ).toBeDefined()
  })

  it("renders every section and a source badge for each setting", async () => {
    ready()
    renderPage()
    await screen.findByRole("heading", { level: 2, name: "Target security" })
    const heads = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)
    expect(heads).toEqual([
      "Target security",
      "Sensor pushes",
      "Remediation aliases",
      "Notifications",
      "Hardware data retention",
      "Change history",
      "Set in config.yaml only",
    ])
    for (const src of ["environment", "admin", "config.yaml", "default"]) {
      expect(screen.getAllByText(`Source: ${src}`).length).toBeGreaterThan(0)
    }
    // each control's aria-describedby includes its badge id
    const sw = screen.getByRole("switch", { name: /allow internal targets/i })
    const ids = (sw.getAttribute("aria-describedby") ?? "").split(" ")
    const badgeId = ids.find((i) => i.endsWith("-source"))!
    expect(document.getElementById(badgeId)?.textContent).toBe("Source: default")
    // environment row is disabled with the lock copy
    const jwks = screen.getByRole("switch", { name: /jwks without certificate checks/i })
    expect(jwks.hasAttribute("disabled")).toBe(true)
    expect(
      screen.getByText(
        "Set by the server environment (QUIRK_ALLOW_INSECURE_JWKS). Change it there. This page cannot override it.",
      ),
    ).toBeDefined()
    // admin rows offer Clear override; environment rows do not
    expect(screen.getAllByRole("button", { name: /clear override/i }).length).toBe(2)
  })

  it("lists the config.yaml-only settings with their reasons", async () => {
    ready()
    renderPage()
    expect(await screen.findByText("security.cors_origins")).toBeDefined()
    expect(screen.getByText("Read once at startup. A change needs a server restart.")).toBeDefined()
    expect(screen.getByText("assessment.logo_path")).toBeDefined()
  })

  it("renders change history newest first with the 50-row footnote", async () => {
    ready(history(50))
    renderPage()
    expect(await screen.findByText("Showing the 50 most recent changes.")).toBeDefined()
    const table = screen.getByRole("table")
    expect(within(table).getAllByRole("row").length).toBe(51)
    await waitFor(() => expect(within(table).getAllByText("sha256:abcdef012345").length).toBe(50))
  })

  it("uses fetchApi for every request", () => {
    for (const src of [pageSource, hookSource]) {
      const stripped = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "")
      expect(/(^|[^.\w])fetch\(/.test(stripped)).toBe(false)
      expect(stripped).toContain("fetchApi(")
    }
  })

  it("adds Server Settings as the last sidebar item", () => {
    const m = sidebarSource.match(/const NAV_ITEMS = \[([\s\S]*?)\n\]/)
    expect(m).not.toBeNull()
    const lines = m![1].split("\n").filter((l) => l.includes("path:"))
    expect(lines[lines.length - 1]).toContain('"/settings"')
    expect(lines[lines.length - 1]).toContain("Server Settings")
  })
})
