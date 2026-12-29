// Phase 279 plan 04 (DASH-18, D-05, D-06, D-07, D-25): the Findings protocol filter reads one
// definition (lib/finding-protocols.json), lists all 28 options in fixed groups, reaches every
// finding through some option (Other catches the rest) and tells a screen reader how many findings
// the filters leave.
//
// `useScanData` is mocked (not `fetchApi`); the real `FindingsPage` is rendered and the real Radix
// Select is driven with user-event. The expected option order comes from the JSON file, which
// tests/test_finding_protocol_options_279.py pins to the UI-SPEC table. The expected row sets are
// computed from the same file, with the odd protocols (undefined, null, blank, unknown, lower case)
// written out here.
//
// jsdom has no layout, so the menu height is asserted as classes, and plan 10 looks at the real
// menu. The classes are assembled at run time: an intact arbitrary-value class written in a
// __tests__ file is scanned by the Tailwind JIT (components/__tests__/tailwind-jit-safety-guard.test.ts).
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import spec from "@/lib/finding-protocols.json"
import type { FindingItem } from "@/types/api"

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: false,
  error: null,
}

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let keySeq = 0
function nextKey(): string {
  keySeq += 1
  return keySeq.toString(16).padStart(64, "0")
}

function makeFinding(overrides: Partial<FindingItem> = {}): FindingItem {
  return {
    id: 1,
    finding_key: nextKey(),
    host: "web01.example.com",
    port: 443,
    severity: "HIGH",
    title: "finding",
    protocol: "TLS",
    ...overrides,
  }
}

type Option = { value: string; label: string; protocols: string[]; catch_all?: boolean }
const OPTIONS: Option[] = spec.groups.flatMap((g) => g.options as Option[])
const LISTED: string[] = OPTIONS.flatMap((o) => o.protocols)

// Protocols no option lists: they belong under Other, and only there (matching is exact).
const ODD: Array<{ key: string; protocol: string | null | undefined }> = [
  { key: "undef", protocol: undefined },
  { key: "null", protocol: null },
  { key: "empty", protocol: "" },
  { key: "blank", protocol: "   " },
  { key: "newfoo", protocol: "FOO-NEW" },
  { key: "lower", protocol: "tls" },
]

const hostOf = (key: string) => `${key.toLowerCase().replace(/[^a-z0-9]/g, "-")}.example.com`

function everyProtocolFixture(): FindingItem[] {
  const listed = LISTED.map((p, i) =>
    makeFinding({ id: i + 1, host: hostOf(`p-${p}`), protocol: p, title: `finding for ${p}`, severity: "MEDIUM" }),
  )
  const odd = ODD.map((o, i) =>
    makeFinding({
      id: 1000 + i,
      host: hostOf(`odd-${o.key}`),
      protocol: o.protocol as string,
      title: `odd ${o.key}`,
      severity: "MEDIUM",
    }),
  )
  return [...listed, ...odd]
}

async function renderFindingsPage() {
  const { FindingsPage } = await import("@/pages/findings")
  return render(<FindingsPage />)
}

function currentHostSet(): string[] {
  const rows = screen.getAllByRole("row").slice(1)
  return rows.map((row) => row.querySelectorAll("td")[1]?.textContent ?? "").sort()
}

async function openProtocol(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("combobox", { name: "Filter by protocol" }))
  return screen.findAllByRole("option")
}

async function chooseProtocol(user: ReturnType<typeof userEvent.setup>, label: string) {
  const options = await openProtocol(user)
  const target = options.find((o) => (o.textContent ?? "") === label)
  expect(target, `option ${label} should exist`).toBeDefined()
  await user.click(target!)
}

const statusText = () => screen.getByRole("status").textContent

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe("FindingsPage protocol filter options (279 D-05, D-06)", () => {
  it("lists the 28 options in the order of the definition file, whatever the findings are", async () => {
    scanDataReturn = { data: { findings: [makeFinding({ protocol: "TLS" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    const options = await openProtocol(user)
    const expected = [spec.all.label, ...OPTIONS.map((o) => o.label)]
    expect(expected).toHaveLength(28)
    expect(options.map((o) => o.textContent ?? "")).toEqual(expected)
  })

  it("takes the options from the file, never from a finding's protocol", async () => {
    scanDataReturn = {
      data: { findings: [makeFinding({ protocol: "<b>injected</b>" }), makeFinding({ protocol: "ZZ-NEVER-LISTED" })] },
      loading: false,
      error: null,
    }
    const user = userEvent.setup()
    await renderFindingsPage()
    const options = await openProtocol(user)
    const texts = options.map((o) => o.textContent ?? "")
    expect(texts).toHaveLength(28)
    expect(texts.join("|")).not.toContain("injected")
    expect(texts.join("|")).not.toContain("ZZ-NEVER-LISTED")
  })

  it("puts the group headings in the menu as named groups that cannot be focused", async () => {
    scanDataReturn = { data: { findings: [makeFinding()] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await openProtocol(user)
    const groups = screen.getAllByRole("group")
    expect(groups.map((g) => g.getAttribute("aria-labelledby") ? document.getElementById(g.getAttribute("aria-labelledby")!)?.textContent : null))
      .toEqual(spec.groups.map((g) => g.heading))
    for (const g of spec.groups) {
      const heading = screen.getByText(g.heading, { selector: "[id]" })
      expect(heading.closest("[role=option]")).toBeNull()
      expect(heading.hasAttribute("tabindex")).toBe(false)
      expect(heading.className).toContain("text-xs")
      expect(heading.className).not.toContain("text-muted-foreground")
    }
    // "All Protocols" sits first and outside every group.
    const first = screen.getAllByRole("option")[0]
    expect(first.textContent).toBe("All Protocols")
    expect(first.closest("[role=group]")).toBeNull()
  })

  it("sizes the protocol trigger, wraps the filter row and caps the menu height (classes)", async () => {
    scanDataReturn = { data: { findings: [makeFinding()] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    const trigger = screen.getByRole("combobox", { name: "Filter by protocol" })
    expect(trigger.className).toContain("w-52")
    expect(trigger.className).not.toContain("w-40")
    expect(screen.getByRole("combobox", { name: "Filter by severity" }).className).toContain("w-40")
    expect(screen.getByRole("combobox", { name: "Filter by segment" }).className).toContain("w-40")
    expect(trigger.parentElement!.className).toContain("flex-wrap")
    await openProtocol(user)
    const listbox = screen.getByRole("listbox")
    const cap = ["max-h-[", "min(24rem,", "var(--radix-select-content-available-height))", "]"].join("")
    expect(listbox.className).toContain(cap)
  })
})

describe("FindingsPage protocol filter reaches every finding (279 D-07, D-20)", () => {
  it(
    "each option shows exactly its rows, and the options together show every row",
    async () => {
      scanDataReturn = { data: { findings: everyProtocolFixture() }, loading: false, error: null }
      const user = userEvent.setup()
      await renderFindingsPage()
      const allHosts = [...LISTED.map((p) => hostOf(`p-${p}`)), ...ODD.map((o) => hostOf(`odd-${o.key}`))].sort()
      const union = new Set<string>()
      for (const option of OPTIONS) {
        await chooseProtocol(user, option.label)
        const want = option.catch_all
          ? ODD.map((o) => hostOf(`odd-${o.key}`)).sort()
          : option.protocols.map((p) => hostOf(`p-${p}`)).sort()
        expect(currentHostSet(), `option ${option.value}`).toEqual(want)
        currentHostSet().forEach((h) => union.add(h))
      }
      expect([...union].sort()).toEqual(allHosts)
    },
    120000,
  )

  it("matches exactly: lower case tls is under Other and not under TLS", async () => {
    scanDataReturn = {
      data: {
        findings: [
          makeFinding({ id: 1, host: "upper.example.com", protocol: "TLS" }),
          makeFinding({ id: 2, host: "lower.example.com", protocol: "tls" }),
        ],
      },
      loading: false,
      error: null,
    }
    const user = userEvent.setup()
    await renderFindingsPage()
    await chooseProtocol(user, "TLS")
    expect(currentHostSet()).toEqual(["upper.example.com"])
    await chooseProtocol(user, "Other")
    expect(currentHostSet()).toEqual(["lower.example.com"])
  })

  it("picks Other from the keyboard: open, End, Enter; Escape changes nothing and returns focus", async () => {
    scanDataReturn = { data: { findings: everyProtocolFixture().slice(-6) }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    const trigger = screen.getByRole("combobox", { name: "Filter by protocol" })
    trigger.focus()
    await user.keyboard("{Enter}")
    await screen.findAllByRole("option")
    await user.keyboard("{Escape}")
    expect(trigger).toHaveTextContent("All Protocols")
    expect(document.activeElement).toBe(trigger)
    await user.keyboard("{Enter}")
    await screen.findAllByRole("option")
    await user.keyboard("{End}")
    await user.keyboard("{Enter}")
    expect(trigger).toHaveTextContent("Other")
    expect(document.activeElement).toBe(trigger)
    expect(currentHostSet()).toEqual(ODD.map((o) => hostOf(`odd-${o.key}`)).sort())
  })
})

describe("FindingsPage empty result (279 D-06, D-25)", () => {
  const NO_MATCH = "No findings match the filters. A protocol with no findings may not have been scanned."
  const NO_MATCH_SHORT = "No findings match the filters."

  it("an option without rows gives one explanatory row that opens nothing", async () => {
    scanDataReturn = { data: { findings: [makeFinding({ protocol: "TLS" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await chooseProtocol(user, "Kerberos")
    const rows = screen.getAllByRole("row").slice(1)
    expect(rows).toHaveLength(1)
    const cells = rows[0].querySelectorAll("td")
    expect(cells).toHaveLength(1)
    expect(cells[0].getAttribute("colspan")).toBe("8")
    expect(cells[0].textContent).toBe(NO_MATCH)
    expect(cells[0].className).toContain("py-6")
    expect(cells[0].className).toContain("text-center")
    expect(cells[0].className).toContain("text-muted-foreground")
    expect(rows[0].className).not.toContain("cursor-pointer")
    expect(rows[0].className).toContain("hover:bg-transparent")
    await user.click(rows[0])
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  // D-37: the second sentence is about a protocol, so it appears only when a protocol is selected.
  it("says only the first sentence when the search box alone left no row", async () => {
    scanDataReturn = { data: { findings: [makeFinding({ protocol: "TLS", title: "alpha" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await user.type(screen.getByRole("textbox", { name: "Search findings" }), "zzz-no-such-title")
    const cells = screen.getAllByRole("row").slice(1)[0].querySelectorAll("td")
    expect(cells[0].textContent).toBe(NO_MATCH_SHORT)
  })

  it("says only the first sentence when the severity filter alone left no row", async () => {
    scanDataReturn = { data: { findings: [makeFinding({ protocol: "TLS", severity: "HIGH" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await user.click(screen.getByRole("combobox", { name: "Filter by severity" }))
    await user.click(await screen.findByRole("option", { name: "INFO" }))
    const cells = screen.getAllByRole("row").slice(1)[0].querySelectorAll("td")
    expect(cells[0].textContent).toBe(NO_MATCH_SHORT)
  })

  it("adds the protocol sentence when a protocol is selected, also beside a search text", async () => {
    scanDataReturn = { data: { findings: [makeFinding({ protocol: "TLS", title: "alpha" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await chooseProtocol(user, "Kerberos")
    await user.type(screen.getByRole("textbox", { name: "Search findings" }), "alpha")
    expect(screen.getAllByRole("row").slice(1)[0].querySelectorAll("td")[0].textContent).toBe(NO_MATCH)
  })

  it("keeps the unchanged empty card when the scan has no findings at all", async () => {
    scanDataReturn = { data: { findings: [] }, loading: false, error: null }
    const { FindingsPage } = await import("@/pages/findings")
    render(<MemoryRouter><FindingsPage /></MemoryRouter>)
    // The card is the only status region, and the filter row is not there.
    const regions = screen.getAllByRole("status")
    expect(regions).toHaveLength(1)
    expect(regions[0].textContent).toContain("No findings recorded in this scan")
    expect(screen.queryByRole("combobox", { name: "Filter by protocol" })).toBeNull()
  })
})

describe("FindingsPage result announcement (279 U-04, D-25)", () => {
  const three = () => [
    makeFinding({ id: 1, host: "a.example.com", protocol: "TLS", severity: "HIGH", segment: "dmz", title: "alpha" }),
    makeFinding({ id: 2, host: "b.example.com", protocol: "TLS", severity: "LOW", segment: "lan", title: "beta" }),
    makeFinding({ id: 3, host: "c.example.com", protocol: "SSH", severity: "HIGH", segment: "dmz", title: "gamma" }),
  ]

  it("is always mounted, polite, screen-reader only and empty while nothing filters", async () => {
    scanDataReturn = { data: { findings: three() }, loading: false, error: null }
    await renderFindingsPage()
    const status = screen.getByRole("status")
    expect(status.getAttribute("aria-live")).toBe("polite")
    expect(status.className).toContain("sr-only")
    expect(status.tagName).toBe("P")
    expect(statusText()).toBe("")
  })

  it("says how many findings match, for 0, 1 and n, over all pages", async () => {
    scanDataReturn = { data: { findings: three() }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await chooseProtocol(user, "TLS")
    expect(statusText()).toBe("2 findings match the filters.")
    await chooseProtocol(user, "SSH")
    expect(statusText()).toBe("1 finding matches the filters.")
    await chooseProtocol(user, "Kerberos")
    expect(statusText()).toBe("No findings match the filters.")
    await chooseProtocol(user, "All Protocols")
    expect(statusText()).toBe("")
  })

  it("counts the rows of every page, not only the page on screen", async () => {
    const many = Array.from({ length: 30 }, (_, i) =>
      makeFinding({ id: i + 1, host: `m${i}.example.com`, protocol: "TLS", severity: "HIGH", title: `many ${i}` }),
    )
    scanDataReturn = { data: { findings: [...many, makeFinding({ id: 99, host: "z.example.com", protocol: "SSH" })] }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await chooseProtocol(user, "TLS")
    expect(screen.getAllByRole("row").slice(1)).toHaveLength(25)
    expect(statusText()).toBe("30 findings match the filters.")
  })

  it("counts the search box, the severity filter and the segment filter too", async () => {
    scanDataReturn = { data: { findings: three() }, loading: false, error: null }
    const user = userEvent.setup()
    await renderFindingsPage()
    await user.type(screen.getByRole("textbox", { name: "Search findings" }), "alpha")
    expect(statusText()).toBe("1 finding matches the filters.")
    await user.clear(screen.getByRole("textbox", { name: "Search findings" }))
    expect(statusText()).toBe("")
    await user.click(screen.getByRole("combobox", { name: "Filter by severity" }))
    await user.click((await screen.findAllByRole("option")).find((o) => o.textContent === "HIGH")!)
    expect(statusText()).toBe("2 findings match the filters.")
    await user.click(screen.getByRole("combobox", { name: "Filter by segment" }))
    await user.click((await screen.findAllByRole("option")).find((o) => o.textContent === "lan")!)
    expect(statusText()).toBe("No findings match the filters.")
    expect(within(screen.getByRole("table")).getByText(/No findings match the filters\./)).toBeInTheDocument()
  })
})
