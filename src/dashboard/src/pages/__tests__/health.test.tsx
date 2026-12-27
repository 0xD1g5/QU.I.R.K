/**
 * Phase 251 Plan 09 (GUIFIRST-02; D-15, UI-3) - Health Check page states.
 */
import { describe, it, expect, beforeAll, afterAll, afterEach, vi } from "vitest"
import { render, screen, waitFor, fireEvent } from "@testing-library/react"
import { http, HttpResponse, delay } from "msw"
import { setupServer } from "msw/node"
import { MemoryRouter } from "react-router-dom"
import { HealthCheckPage } from "@/pages/health"
import { EmptyStateCard } from "@/components/EmptyStateCard"
import hookSource from "@/hooks/useDoctor.ts?raw"
import pageSource from "@/pages/health.tsx?raw"
import badgeSource from "@/components/HealthStatusBadge.tsx?raw"

vi.mock("@/lib/api", () => ({
  fetchApi: (path: string, options?: RequestInit) => fetch(path, options),
}))

const server = setupServer()
beforeAll(() => server.listen({ onUnhandledRequest: "error" }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

type Check = {
  name: string
  status: "ok" | "warn" | "fail" | "n-a"
  detail: string
  remediation: string
  informational: boolean
}

function check(over: Partial<Check> & { name: string }): Check {
  return { status: "ok", detail: "fine", remediation: "", informational: false, ...over }
}

function body(checks: Check[], checked_at = "2026-12-05T10:00:00Z") {
  return { checks, checked_at }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <HealthCheckPage />
    </MemoryRouter>,
  )
}

describe("HealthCheckPage", () => {
  it("shows the loading skeleton and a disabled Running Checks button", async () => {
    server.use(
      http.get("/api/doctor", async () => {
        await delay(200)
        return HttpResponse.json(body([check({ name: "Python environment" })]))
      }),
    )
    renderPage()
    const skeleton = screen.getByRole("status", { name: "Running health checks" })
    expect(skeleton.querySelectorAll(".h-24")).toHaveLength(1)
    expect(skeleton.querySelectorAll(".h-10")).toHaveLength(10)
    const btn = screen.getByRole("button", { name: /Running Checks/ })
    expect((btn as HTMLButtonElement).disabled).toBe(true)
    await screen.findByText("All checks passed")
  })

  it("titles the summary by fail over warn over ok with singular and plural", async () => {
    server.use(
      http.get("/api/doctor", () =>
        HttpResponse.json(
          body([
            check({ name: "A", status: "fail" }),
            check({ name: "B", status: "warn" }),
            check({ name: "C", status: "warn" }),
          ]),
        ),
      ),
    )
    renderPage()
    expect(await screen.findByText("1 check failed")).toBeDefined()
    expect(
      screen.getByText("Fix the failed checks below. Scans may not run correctly until they pass."),
    ).toBeDefined()
    expect(screen.getByText(/Checked at /)).toBeDefined()
  })

  it("says Ready with a warning when nothing failed", async () => {
    server.use(
      http.get("/api/doctor", () =>
        HttpResponse.json(body([check({ name: "A", status: "warn" }), check({ name: "B", status: "n-a" })])),
      ),
    )
    renderPage()
    expect(await screen.findByText("Ready, with 1 warning")).toBeDefined()
  })

  it("says All checks passed for ok and n-a", async () => {
    server.use(
      http.get("/api/doctor", () =>
        HttpResponse.json(body([check({ name: "A" }), check({ name: "B", status: "n-a" })])),
      ),
    )
    renderPage()
    expect(await screen.findByText("All checks passed")).toBeDefined()
    expect(screen.getByText("This server is ready to scan.")).toBeDefined()
  })

  it("renders rows in server order with badges, informational and fix lines", async () => {
    server.use(
      http.get("/api/doctor", () =>
        HttpResponse.json(
          body([
            check({ name: "Zeta", status: "fail", remediation: "Install it", informational: true }),
            check({ name: "Alpha", status: "warn" }),
            check({ name: "Mid", status: "n-a" }),
            check({ name: "Last", status: "ok" }),
          ]),
        ),
      ),
    )
    renderPage()
    await screen.findByText("Zeta")
    const rows = screen.getAllByRole("row").slice(1)
    expect(rows.map((r) => r.querySelector("td")?.textContent)).toEqual([
      "ZetaInformational",
      "Alpha",
      "Mid",
      "Last",
    ])
    expect(screen.getByText("Informational")).toBeDefined()
    expect(screen.getByText("Fix: Install it")).toBeDefined()
    expect(screen.getByLabelText("status: Failed")).toBeDefined()
    expect(screen.getByLabelText("status: Warning")).toBeDefined()
    expect(screen.getByLabelText("status: Not applicable")).toBeDefined()
    expect(screen.getByLabelText("status: OK")).toBeDefined()
  })

  it("shows the empty card witnessing doctor", async () => {
    server.use(http.get("/api/doctor", () => HttpResponse.json(body([]))))
    const { container } = renderPage()
    expect(
      await screen.findByText(
        "The server returned no checks. Update the dashboard server, then select Run Health Check Again.",
      ),
    ).toBeDefined()
    expect(container.querySelector('[data-a11y-empty="doctor"]')).not.toBeNull()
  })

  it("shows an error alert with the HTTP status on a first-load 500", async () => {
    server.use(http.get("/api/doctor", () => new HttpResponse(null, { status: 500 })))
    const { container } = renderPage()
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toContain("(HTTP 500)")
    expect(alert.querySelector("p")?.className).toContain("text-destructive")
    expect(container.querySelector("[data-a11y-empty]")).toBeNull()
  })

  it("shows the network copy when the request cannot be made", async () => {
    server.use(http.get("/api/doctor", () => HttpResponse.error()))
    const { container } = renderPage()
    const alert = await screen.findByRole("alert")
    expect(alert.textContent).toBe(
      "The health check could not be run. Check that the dashboard API is reachable, then select Run Health Check Again.",
    )
    expect(container.querySelector("[data-a11y-empty]")).toBeNull()
  })

  it("keeps results on screen while re-running and returns focus to the button", async () => {
    let n = 0
    server.use(
      http.get("/api/doctor", async () => {
        n += 1
        if (n > 1) await delay(100)
        return HttpResponse.json(body([check({ name: n === 1 ? "First" : "Second" })]))
      }),
    )
    renderPage()
    await screen.findByText("First")
    fireEvent.click(screen.getByRole("button", { name: "Run Health Check Again" }))
    const busy = await screen.findByRole("button", { name: /Running Checks/ })
    expect((busy as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText("First")).toBeDefined()
    expect(screen.getByRole("table").getAttribute("aria-busy")).toBe("true")
    await screen.findByText("Second")
    const btn = await screen.findByRole("button", { name: "Run Health Check Again" })
    await waitFor(() => expect(document.activeElement).toBe(btn))
    expect(screen.getByRole("table").getAttribute("aria-busy")).not.toBe("true")
  })

  it("keeps the previous results and focuses a banner when a re-run fails", async () => {
    let n = 0
    server.use(
      http.get("/api/doctor", () => {
        n += 1
        if (n === 1) return HttpResponse.json(body([check({ name: "Kept" })]))
        return new HttpResponse(null, { status: 503 })
      }),
    )
    renderPage()
    await screen.findByText("Kept")
    fireEvent.click(screen.getByRole("button", { name: "Run Health Check Again" }))
    const banner = await screen.findByRole("alert")
    expect(banner.textContent).toContain("The health check could not be run again (HTTP 503). The results below are from ")
    expect(screen.getByText("Kept")).toBeDefined()
    await waitFor(() => expect(document.activeElement).toBe(banner))
    expect(banner.getAttribute("tabindex")).toBe("-1")
  })

  it("focuses the banner when the re-run is clicked before the first load's effects have run", async () => {
    let n = 0
    server.use(
      http.get("/api/doctor", () => {
        n += 1
        if (n === 1) return HttpResponse.json(body([check({ name: "Kept" })]))
        return new HttpResponse(null, { status: 503 })
      }),
    )
    // A MutationObserver callback runs after React commits the results and before it flushes
    // that commit's effects, which is the gap a loaded CI runner hit at random.
    let clicked = false
    const observer = new MutationObserver(() => {
      if (clicked || !screen.queryByText("Kept")) return
      clicked = true
      screen.getByRole("button", { name: "Run Health Check Again" }).click()
    })
    observer.observe(document.body, { childList: true, subtree: true })
    try {
      renderPage()
      const banner = await screen.findByRole("alert")
      expect(clicked).toBe(true)
      await waitFor(() => expect(document.activeElement).toBe(banner))
    } finally {
      observer.disconnect()
    }
  })

  it("does not poll", async () => {
    let n = 0
    server.use(
      http.get("/api/doctor", () => {
        n += 1
        return HttpResponse.json(body([check({ name: "Once" })]))
      }),
    )
    renderPage()
    await screen.findByText("Once")
    await new Promise((r) => setTimeout(r, 150))
    expect(n).toBe(1)
    for (const src of [hookSource, pageSource]) {
      expect(src).not.toMatch(/setInterval|refetchInterval/)
    }
    expect(hookSource).toContain("/api/doctor")
  })

  it("uses no ds-ok text and no raw HTML injection", () => {
    expect(pageSource + badgeSource).not.toContain("ds-ok")
    expect(pageSource + badgeSource).not.toContain("dangerouslySetInnerHTML")
  })
})

describe("EmptyStateCard tone", () => {
  it("renders the default byte-identical shape", () => {
    const { container } = render(<EmptyStateCard message="Nothing" emptyFor="x" />)
    const card = container.firstElementChild as HTMLElement
    expect(card.getAttribute("role")).toBe("status")
    expect(card.getAttribute("data-a11y-empty")).toBe("x")
    const p = card.querySelector("p") as HTMLElement
    expect(p.className).toBe("text-muted-foreground text-sm")
  })

  it("renders an alert with destructive text for tone error", () => {
    const { container } = render(<EmptyStateCard message="Bad" tone="error" />)
    const card = container.firstElementChild as HTMLElement
    expect(card.getAttribute("role")).toBe("alert")
    expect(card.querySelector("p")?.className).toContain("text-destructive")
    expect(card.querySelector("p")?.className).not.toContain("text-muted-foreground")
  })

  it("re-announces a repeated first-load failure on retry (alert re-mounts)", async () => {
    let n = 0
    server.use(
      http.get("/api/doctor", async () => {
        n += 1
        if (n > 1) await delay(50)
        return new HttpResponse(null, { status: 503 })
      }),
    )
    renderPage()
    const first = await screen.findByRole("alert")
    fireEvent.click(screen.getByRole("button", { name: "Run Health Check Again" }))
    await waitFor(() => expect(n).toBe(2))
    await screen.findByRole("button", { name: "Run Health Check Again" })
    const second = screen.getByRole("alert")
    expect(second.textContent).toBe(first.textContent)
    expect(second).not.toBe(first)
  })
})
