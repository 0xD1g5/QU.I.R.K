/**
 * Phase 250 Plan 14 (ADMIN-04; D-13, D-15, A-07, A-08) - Server Settings save flows.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, beforeEach, vi } from "vitest"
import { render, screen, within, waitFor, fireEvent } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"
import pageSource from "@/pages/settings.tsx?raw"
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
let puts: Array<Record<string, unknown>> = []
let deletes: string[] = []
let current: Over = {}
let historyFetches = 0
let putResponder: ((body: { changes: Record<string, unknown> }) => Response | null) | null = null

beforeEach(() => {
  puts = []
  deletes = []
  current = {}
  historyFetches = 0
  putResponder = null
  server.use(
    http.get("/api/settings", () => HttpResponse.json(payload(current))),
    http.get("/api/settings/history", () => {
      historyFetches += 1
      return HttpResponse.json({ entries: history() })
    }),
    http.put("/api/settings", async ({ request }) => {
      const body = (await request.json()) as { changes: Record<string, unknown> }
      puts.push(body.changes)
      const custom = putResponder?.(body)
      if (custom) return custom
      for (const [k, v] of Object.entries(body.changes)) {
        current[k] = { value: v, source: "admin" }
      }
      return HttpResponse.json(payload(current))
    }),
    http.delete("/api/settings/:key", ({ params }) => {
      deletes.push(String(params.key))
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

const EMAIL_INTERNAL = (flag: boolean): Record<string, Record<string, unknown>> => ({
  email: {
    smtp_host: "smtp.corp.example",
    smtp_from: "q@corp.example",
    recipients: ["a@corp.example"],
    allow_internal: flag,
  },
})

const INTERNAL_REASON =
  "Server policy: lets this channel reach loopback and private addresses, which loosens the SSRF guard. Set it in config.yaml; a channel saved on this page cannot reach internal hosts. Cloud-metadata and link-local addresses are refused when the destination is checked before sending."

describe("ServerSettingsPage sections", () => {
  it("Save Target Security is disabled until the section changes", async () => {
    await open()
    const save = screen.getByRole("button", { name: "Save Target Security" })
    expect(save.getAttribute("aria-disabled")).toBe("true")
    await userEvent.click(screen.getByRole("switch", { name: /allow cleartext broker probes/i }))
    expect(save.getAttribute("aria-disabled")).toBeNull()
  })

  it("turning on Allow internal targets asks for confirmation", async () => {
    await open()
    await userEvent.click(screen.getByRole("switch", { name: /allow internal targets/i }))
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    const dlg = await screen.findByRole("dialog")
    expect(within(dlg).getByText("Loosen target security?")).toBeDefined()
    expect(within(dlg).getByText("Allow internal targets: off → on")).toBeDefined()
    await userEvent.click(within(dlg).getByRole("button", { name: "Go Back" }))
    expect(puts).toHaveLength(0)
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Save Changes" }))
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toEqual({ "security.allow_internal_targets": true })
  })

  it("clearing trusted targets asks for confirmation", async () => {
    await open()
    await userEvent.clear(screen.getByRole("textbox", { name: /trusted targets/i }))
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    const dlg = await screen.findByRole("dialog")
    expect(within(dlg).getByText("Trusted targets: list cleared (any target allowed)")).toBeDefined()
    expect(puts).toHaveLength(0)
  })

  it("280.1: the AD CS password switch is off by default and asks before it is turned on", async () => {
    await open()
    const sw = screen.getByRole("switch", { name: /send the ad cs password without verified tls/i })
    expect(sw.getAttribute("aria-checked")).toBe("false")
    await userEvent.click(sw)
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    const dlg = await screen.findByRole("dialog")
    expect(within(dlg).getByText("Send the AD CS password without verified TLS: off → on")).toBeDefined()
    expect(puts).toHaveLength(0)
  })

  it("a tightening change saves without a dialog", async () => {
    current = { "security.allow_cleartext_broker_probe": { value: true, source: "admin" } }
    await open()
    await userEvent.click(screen.getByRole("switch", { name: /allow cleartext broker probes/i }))
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(puts[0]).toEqual({ "security.allow_cleartext_broker_probe": false })
    const saved = await screen.findByText("Saved.")
    expect(saved.getAttribute("role")).toBe("status")
    expect(pageSource).not.toContain("ds-ok")
    await waitFor(() => expect(historyFetches).toBeGreaterThan(1))
  })

  it("a 422 renders under the field and focus moves to it", async () => {
    putResponder = () =>
      HttpResponse.json(
        { detail: "security.trusted_targets: an entry is not a valid CIDR range" },
        { status: 422 },
      )
    await open()
    const ta = screen.getByRole("textbox", { name: /trusted targets/i })
    await userEvent.clear(ta)
    await userEvent.type(ta, "10.0.0.0/99")
    await userEvent.click(screen.getByRole("button", { name: "Save Target Security" }))
    expect(await screen.findByText("an entry is not a valid CIDR range")).toBeDefined()
    await waitFor(() => expect(document.activeElement).toBe(ta))
  })

  it("a 422 without a field shows the section banner", async () => {
    putResponder = () =>
      HttpResponse.json(
        { detail: "remediation_aliases: has entries that are ignored (self-map, chain or cycle)" },
        { status: 422 },
      )
    await open()
    await userEvent.click(screen.getByRole("button", { name: "Add alias" }))
    await userEvent.type(screen.getByRole("textbox", { name: "Old host, row 2" }), "a.example")
    await userEvent.type(screen.getByRole("textbox", { name: "Current host, row 2" }), "b.example")
    await userEvent.click(screen.getByRole("button", { name: "Save Aliases" }))
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(
      "Remediation aliases was not saved: remediation_aliases: has entries that are ignored (self-map, chain or cycle). Fix the value and save again.",
    )
  })

  it("alias editor adds, removes and saves rows", async () => {
    await open()
    expect(screen.getByRole("textbox", { name: "Old host, row 1" })).toBeDefined()
    await userEvent.click(screen.getByRole("button", { name: "Add alias" }))
    await userEvent.type(screen.getByRole("textbox", { name: "Old host, row 2" }), "x.example")
    await userEvent.type(screen.getByRole("textbox", { name: "Current host, row 2" }), "y.example")
    await userEvent.click(screen.getByRole("button", { name: "Remove alias old.corp.example" }))
    await userEvent.click(screen.getByRole("button", { name: "Save Aliases" }))
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toEqual({ remediation_aliases: { "x.example": "y.example" } })
  })

  it("notifications accept env-var names only and hint on a bad name without blocking save", async () => {
    await open()
    expect(document.querySelector('input[type="password"]')).toBeNull()
    await userEvent.click(screen.getByRole("switch", { name: "Slack" }))
    const env = screen.getByRole("textbox", { name: /webhook url env var/i })
    expect(env.getAttribute("placeholder")).toBe("QUIRK_NOTIFY_SLACK_WEBHOOK")
    expect(
      screen.getAllByText(
        "Name an environment variable that starts with QUIRK_NOTIFY_. The value never leaves the server.",
      ).length,
    ).toBeGreaterThan(0)
    await userEvent.type(env, "AWS_SECRET_ACCESS_KEY")
    expect(screen.getByText("Use a name that starts with QUIRK_NOTIFY_.")).toBeDefined()
    await userEvent.clear(env)
    await userEvent.type(env, "bad name!")
    expect(
      screen.getByText(
        "This does not look like an environment variable name. Use letters, digits and underscores.",
      ),
    ).toBeDefined()
    const save = screen.getByRole("button", { name: "Save Notifications" })
    expect(save.getAttribute("aria-disabled")).toBeNull()
    await userEvent.clear(env)
    await userEvent.type(env, "QUIRK_NOTIFY_SLACK_WEBHOOK")
    await userEvent.click(save)
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toEqual({
      notifications: {
        notify_on_hardware_lifecycle: false,
        slack: { slack_webhook_env: "QUIRK_NOTIFY_SLACK_WEBHOOK" },
      },
    })
  })

  it("shows the config.yaml internal-hosts line and the save notice for an opted-in channel", async () => {
    current = { notifications: { source: "config.yaml", value: EMAIL_INTERNAL(true) } }
    await open()
    const line = document.getElementById("notify-email-internal")
    expect(line).not.toBeNull()
    expect(line?.textContent).toContain("Internal hosts: allowed by config.yaml")
    expect(line?.textContent).toContain(
      "Set in config.yaml only. This lets the channel reach loopback and private addresses; cloud-metadata and link-local addresses are refused when the destination is checked before sending.",
    )
    expect(line?.querySelector('[role="switch"]')).toBeNull()
    const notice = document.getElementById("notifications-internal-notice")
    expect(notice?.getAttribute("role")).toBe("note")
    expect(notice?.textContent).toBe(
      "Saving here replaces the notifications block from config.yaml. Channels saved on this page cannot reach internal hosts. To keep internal delivery, edit config.yaml instead.",
    )
  })

  it("shows neither the line nor the notice when allow_internal is false or absent", async () => {
    current = { notifications: { source: "config.yaml", value: EMAIL_INTERNAL(false) } }
    const first = render(
      <MemoryRouter>
        <ServerSettingsPage />
      </MemoryRouter>,
    )
    await screen.findByRole("heading", { level: 2, name: "Target security" })
    expect(document.getElementById("notify-email-internal")).toBeNull()
    expect(document.getElementById("notifications-internal-notice")).toBeNull()
    first.unmount()
    const noKey = EMAIL_INTERNAL(false)
    delete (noKey.email as Record<string, unknown>).allow_internal
    current = { notifications: { source: "config.yaml", value: noKey } }
    await open()
    expect(document.getElementById("notify-email-internal")).toBeNull()
    expect(document.getElementById("notifications-internal-notice")).toBeNull()
  })

  it("shows neither the line nor the notice for an admin-saved block", async () => {
    current = { notifications: { source: "admin", value: EMAIL_INTERNAL(true) } }
    await open()
    expect(document.getElementById("notify-email-internal")).toBeNull()
    expect(document.getElementById("notifications-internal-notice")).toBeNull()
  })

  it("never sends allow_internal in the saved notifications payload", async () => {
    current = { notifications: { source: "config.yaml", value: EMAIL_INTERNAL(true) } }
    await open()
    fireEvent.change(screen.getByLabelText("SMTP host"), { target: { value: "smtp2.corp.example" } })
    await userEvent.click(screen.getByRole("button", { name: "Save Notifications" }))
    await waitFor(() => expect(puts).toHaveLength(1))
    const sent = puts[0].notifications as Record<string, Record<string, unknown>>
    expect(sent.email.smtp_host).toBe("smtp2.corp.example")
    expect(JSON.stringify(puts[0])).not.toContain("allow_internal")
  })

  it("lists the three notification allow_internal keys in the config.yaml-only card with the server-policy reason", async () => {
    await open()
    for (const ch of ["email", "webhook", "slack"]) {
      expect(screen.getByText(`notifications.${ch}.allow_internal`)).toBeDefined()
    }
    expect(screen.getAllByText(INTERNAL_REASON)).toHaveLength(3)
  })

  it("retention saves both day values", async () => {
    await open()
    const a = screen.getByLabelText("Hardware history (days)")
    const b = screen.getByLabelText("Hardware drift events (days)")
    fireEvent.change(a, { target: { value: "90" } })
    fireEvent.change(b, { target: { value: "30" } })
    await userEvent.click(screen.getByRole("button", { name: "Save Retention" }))
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toEqual({
      "scan.hardware_history_retention_days": 90,
      "scan.hardware_drift_event_retention_days": 30,
    })
  })

  it("Clear override confirms and calls DELETE", async () => {
    await open()
    const before = historyFetches
    const btns = screen.getAllByRole("button", { name: /clear override/i })
    await userEvent.click(btns[0])
    const dlg = await screen.findByRole("dialog")
    expect(within(dlg).getByText("Clear this override?")).toBeDefined()
    await userEvent.click(within(dlg).getByRole("button", { name: "Keep Override" }))
    expect(deletes).toHaveLength(0)
    await userEvent.click(screen.getAllByRole("button", { name: /clear override/i })[0])
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Clear Override" }))
    await waitFor(() => expect(deletes).toEqual(["security.trusted_targets"]))
    await waitFor(() => expect(historyFetches).toBeGreaterThan(before))
  })

  it("other sections stay usable while one saves", async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => {
      release = r
    })
    server.use(
      http.put("/api/settings", async () => {
        await gate
        return HttpResponse.json(payload())
      }),
    )
    await open()
    fireEvent.change(screen.getByLabelText("Hardware history (days)"), { target: { value: "90" } })
    await userEvent.click(screen.getByRole("button", { name: "Save Retention" }))
    expect(await screen.findByRole("button", { name: "Saving..." })).toBeDefined()
    expect(screen.getByLabelText("Hardware history (days)").hasAttribute("disabled")).toBe(true)
    expect(screen.getByRole("switch", { name: /allow internal targets/i }).hasAttribute("disabled")).toBe(false)
    release()
    await waitFor(() => expect(screen.queryByRole("button", { name: "Saving..." })).toBeNull())
  })
})
