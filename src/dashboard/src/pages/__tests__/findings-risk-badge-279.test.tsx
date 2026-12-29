// Phase 279 plan 05 (DASH-19, D-08, D-09, D-14, D-32): the Findings table shows a badge from the class
// the server sends and a label for the source code. No page compares the quantum_risk sentence.
// `useScanData` and `useFindingStoryline` are mocked; the real FindingsPage is rendered.
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import type { FindingItem } from "@/types/api"
import { SOURCE_LABELS } from "@/lib/finding-protocols"

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: false,
  error: null,
}

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

vi.mock("@/hooks/useFindingStoryline", () => ({
  useFindingStoryline: () => ({ data: null, loading: false, error: null, retry: () => {} }),
}))

const SENTENCE_V = "Quantum computers running Shor's algorithm could break this key."
const SENTENCE_R = "Weak today: a classical attacker can already break this hash."

let seq = 0
function make(overrides: Partial<FindingItem> & { title: string }): FindingItem {
  seq += 1
  return {
    id: seq,
    finding_key: seq.toString(16).padStart(64, "0"),
    host: `host-${seq}.example.com`,
    port: 443,
    severity: "HIGH",
    protocol: "TLS",
    source: "tls",
    ...overrides,
  }
}

async function renderPage(findings: FindingItem[]) {
  scanDataReturn = { data: { findings }, loading: false, error: null }
  const { FindingsPage } = await import("@/pages/findings")
  return render(<FindingsPage />)
}

function rowOf(title: string): HTMLElement {
  const cell = screen.getByText(title)
  return cell.closest("tr") as HTMLElement
}

function cells(title: string): HTMLElement[] {
  return Array.from(rowOf(title).querySelectorAll("td")) as HTMLElement[]
}

const RISK = 5
const SOURCE = 6

function titleOrder(): string[] {
  return screen
    .getAllByRole("row")
    .slice(1)
    .map((r) => r.querySelectorAll("td")[3]?.textContent ?? "")
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe("Findings table: risk class badge (D-08, D-14)", () => {
  it("shows the class word as a badge for Vulnerable, At Risk and Safe, with the pair of its class", async () => {
    await renderPage([
      make({ title: "row-v", quantum_risk: SENTENCE_V, quantum_risk_class: "Vulnerable" }),
      make({ title: "row-r", quantum_risk: SENTENCE_R, quantum_risk_class: "At Risk" }),
      make({ title: "row-s", quantum_risk: "Safe", quantum_risk_class: "Safe" }),
    ])
    const v = cells("row-v")[RISK]
    const r = cells("row-r")[RISK]
    const s = cells("row-s")[RISK]
    expect(v.textContent).toBe("Vulnerable")
    expect(r.textContent).toBe("At Risk")
    expect(s.textContent).toBe("Safe")
    expect((v.firstElementChild as HTMLElement).className).toContain("status-critical")
    expect((r.firstElementChild as HTMLElement).className).toContain("status-warning")
    expect((s.firstElementChild as HTMLElement).className).toContain("status-safe-deep")
  })

  it("takes the colour from the class and not from the sentence", async () => {
    await renderPage([
      make({ title: "row-x", quantum_risk: "Vulnerable: RSA", quantum_risk_class: "At Risk" }),
    ])
    const cell = cells("row-x")[RISK]
    expect(cell.textContent).toBe("At Risk")
    expect((cell.firstElementChild as HTMLElement).className).toContain("status-warning")
    expect((cell.firstElementChild as HTMLElement).className).not.toContain("status-critical")
  })

  it("gives no badge when a sentence says Vulnerable but there is no class, and never shows the sentence", async () => {
    await renderPage([
      make({ title: "row-n", quantum_risk: "Vulnerable to Shor", quantum_risk_class: null }),
      make({ title: "row-o", quantum_risk: "Vulnerable to Shor" }),
    ])
    for (const t of ["row-n", "row-o"]) {
      const cell = cells(t)[RISK]
      expect(cell.querySelector("[class*='status-critical']")).toBeNull()
      expect(cell.textContent).toBe("—No class")
      expect(cell.querySelector("span[aria-hidden='true']")?.textContent).toBe("—")
      expect(cell.querySelector(".sr-only")?.textContent).toBe("No class")
    }
    expect(screen.getByRole("table").textContent).not.toContain("Vulnerable to Shor")
  })

  it("treats a class word the list does not know as no class", async () => {
    await renderPage([
      make({ title: "row-u", quantum_risk: "x", quantum_risk_class: "Catastrophic" }),
      make({ title: "row-l", quantum_risk: "x", quantum_risk_class: "vulnerable" }),
    ])
    for (const t of ["row-u", "row-l"]) {
      const cell = cells(t)[RISK]
      expect(cell.textContent).toBe("—No class")
      expect(cell.querySelector("[class*='status-']")).toBeNull()
    }
  })

  it("keeps the sentence out of the table", async () => {
    await renderPage([make({ title: "row-v", quantum_risk: SENTENCE_V, quantum_risk_class: "Vulnerable" })])
    expect(screen.getByRole("table").textContent).not.toContain("Shor")
  })

  it("sorts Vulnerable, At Risk, Safe, none ascending and the reverse descending", async () => {
    const user = userEvent.setup()
    await renderPage([
      make({ title: "t-none", quantum_risk_class: null }),
      make({ title: "t-safe", quantum_risk_class: "Safe" }),
      make({ title: "t-risk", quantum_risk_class: "At Risk" }),
      make({ title: "t-vuln", quantum_risk_class: "Vulnerable" }),
      make({ title: "t-unknown", quantum_risk_class: "Odd" }),
    ])
    const header = screen.getByRole("columnheader", { name: "Quantum Risk" })
    await user.click(header)
    const asc = titleOrder()
    expect(asc.slice(0, 3)).toEqual(["t-vuln", "t-risk", "t-safe"])
    expect(new Set(asc.slice(3))).toEqual(new Set(["t-none", "t-unknown"]))
    await user.click(header)
    const desc = titleOrder()
    expect(new Set(desc.slice(0, 2))).toEqual(new Set(["t-none", "t-unknown"]))
    expect(desc.slice(2)).toEqual(["t-safe", "t-risk", "t-vuln"])
  })
})

describe("Findings table: search (D-08, D-09)", () => {
  it("finds the class word and the source label, and not the sentence or the code", async () => {
    const user = userEvent.setup()
    await renderPage([
      make({ title: "f-vuln", quantum_risk: SENTENCE_V, quantum_risk_class: "Vulnerable", source: "tls" }),
      make({ title: "f-risk", quantum_risk: SENTENCE_R, quantum_risk_class: "At Risk", source: "rest_fuzz" }),
      make({ title: "f-none", quantum_risk: "Not a quantum risk", quantum_risk_class: null, source: "service" }),
    ])
    const box = screen.getByRole("textbox", { name: "Search findings" })

    await user.type(box, "At Risk")
    expect(titleOrder()).toEqual(["f-risk"])

    await user.clear(box)
    await user.type(box, "Service detection")
    expect(titleOrder()).toEqual(["f-none"])

    await user.clear(box)
    await user.type(box, "REST fuzzing")
    expect(titleOrder()).toEqual(["f-risk"])

    // The sentence is not searched, and neither is the code.
    await user.clear(box)
    await user.type(box, "Shor")
    expect(titleOrder().filter((t) => t.startsWith("f-"))).toEqual([])

    await user.clear(box)
    await user.type(box, "rest_fuzz")
    expect(titleOrder().filter((t) => t.startsWith("f-"))).toEqual([])
  })
})

describe("Findings table: Source column (D-09, D-19, D-32)", () => {
  it("shows the label for every code the API can send", async () => {
    const codes = Object.keys(SOURCE_LABELS)
    expect(codes.length).toBe(25)
    await renderPage(codes.map((c) => make({ title: `src-${c}`, source: c })))
    for (const c of codes) {
      expect(cells(`src-${c}`)[SOURCE].textContent).toBe(SOURCE_LABELS[c])
    }
    expect(cells("src-service")[SOURCE].textContent).toBe("Service detection")
    expect(cells("src-scan")[SOURCE].textContent).toBe("Scan run")
    expect(cells("src-saml")[SOURCE].textContent).toBe("SAML/OIDC")
  })

  it("shows an unknown code as sent", async () => {
    await renderPage([make({ title: "src-new", source: "future_scanner" })])
    expect(cells("src-new")[SOURCE].textContent).toBe("future_scanner")
  })

  it("shows Not recorded for a blank, null, whitespace or missing source", async () => {
    await renderPage([
      make({ title: "b-empty", source: "" }),
      make({ title: "b-null", source: null as unknown as string }),
      make({ title: "b-space", source: "   " }),
      make({ title: "b-missing", source: undefined }),
    ])
    for (const t of ["b-empty", "b-null", "b-space", "b-missing"]) {
      expect(cells(t)[SOURCE].textContent).toBe("Not recorded")
    }
  })

  it("does not read a code off the object prototype", async () => {
    await renderPage([make({ title: "p-ctor", source: "constructor" })])
    expect(cells("p-ctor")[SOURCE].textContent).toBe("constructor")
  })
})

describe("Findings drawer: Quantum Context (D-08)", () => {
  async function open(f: FindingItem) {
    const user = userEvent.setup()
    await renderPage([f])
    await user.click(screen.getByText(f.title))
    return await screen.findByRole("dialog")
  }

  it("shows the badge and then the sentence as text", async () => {
    const dialog = await open(
      make({ title: "d-both", quantum_risk: SENTENCE_V, quantum_risk_class: "Vulnerable" }),
    )
    expect(within(dialog).getByText("Quantum Context")).toBeInTheDocument()
    const badge = within(dialog).getByText("Vulnerable")
    expect(badge.className).toContain("status-critical")
    const sentence = within(dialog).getByText(SENTENCE_V)
    expect(sentence.tagName).toBe("P")
    expect(badge.compareDocumentPosition(sentence) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(dialog.textContent).not.toContain("Algorithm classified as")
  })

  it("shows the badge alone when the text is only the class word or missing", async () => {
    const dialog = await open(make({ title: "d-word", quantum_risk: "At Risk", quantum_risk_class: "At Risk" }))
    expect(within(dialog).getAllByText("At Risk")).toHaveLength(1)
    expect(within(dialog).getByText("Quantum Context")).toBeInTheDocument()
    cleanup()
    const dialog2 = await open(make({ title: "d-empty", quantum_risk: "", quantum_risk_class: "At Risk" }))
    expect(within(dialog2).getAllByText("At Risk")).toHaveLength(1)
    expect(within(dialog2).getByText("Quantum Context")).toBeInTheDocument()
  })

  it("shows the sentence alone when there is text and no class", async () => {
    const dialog = await open(make({ title: "d-text", quantum_risk: "Not a quantum risk: NULL suite", quantum_risk_class: null }))
    expect(within(dialog).getByText("Quantum Context")).toBeInTheDocument()
    expect(within(dialog).getByText("Not a quantum risk: NULL suite")).toBeInTheDocument()
    expect(dialog.querySelector("[class*='status-critical']")).toBeNull()
    expect(dialog.querySelector("[class*='status-warning']")).toBeNull()
  })

  it("shows no block with neither", async () => {
    const dialog = await open(make({ title: "d-none", quantum_risk: "", quantum_risk_class: null }))
    expect(within(dialog).queryByText("Quantum Context")).toBeNull()
  })
})
