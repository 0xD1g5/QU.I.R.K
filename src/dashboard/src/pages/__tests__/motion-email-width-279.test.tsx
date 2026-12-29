// Phase 279 plan 10 and review fix D-36: the Finding column (plan 06) made the email table 67 px wider than the content
// area of a 1280 px window. The first fix (break-all) cut cipher suite names in the middle of a word and stacked them
// 12 lines high at 1024 px. A suite name may now break only after an underscore: the cell holds the whole name as text
// with a <wbr> break opportunity after each underscore, never a class that allows a break anywhere.
// jsdom has no layout, so the handle is the markup; the real widths were measured in a browser (279-evidence).
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null }

afterEach(() => {
  cleanup()
})

const SUITE = "TLS_RSA_WITH_AES_128_CBC_SHA"
const LONG = "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"

function row(over: Record<string, unknown>) {
  return {
    host: "m.test", port: 465, severity: "HIGH", title: "weak cipher suite", protocol: "SMTPS",
    description: "", remediation: "", quantum_risk: "quantum-vulnerable", tls_version: "TLSv1.2",
    cipher_suite: SUITE, plaintext_exposed: false, starttls_warning: false, ...over,
  }
}

async function renderMotion(findings: unknown[]) {
  scanDataReturn = { data: { motion_findings: findings }, loading: false, error: null }
  const { MotionPage } = await import("@/pages/motion")
  render(<MotionPage />)
}

/** The break positions of a cell: the text before each <wbr>, and the full text. */
function breaks(cell: HTMLElement) {
  const parts: string[] = []
  let current = ""
  for (const node of Array.from(cell.childNodes)) {
    if (node.nodeType === Node.TEXT_NODE) current += node.textContent ?? ""
    else if ((node as HTMLElement).tagName === "WBR") {
      parts.push(current)
      current = ""
    }
  }
  parts.push(current)
  return { parts, text: cell.textContent ?? "" }
}

describe("MotionPage suite names break only after an underscore (D-36)", () => {
  it("email table: a <wbr> follows each underscore, the whole name stays one text, and no class breaks inside a word", async () => {
    await renderMotion([row({})])
    const region = screen.getByRole("table")
    const cell = within(region).getByText(SUITE)
    const { parts, text } = breaks(cell)
    expect(text).toBe(SUITE)
    expect(parts).toEqual(["TLS_", "RSA_", "WITH_", "AES_", "128_", "CBC_", "SHA"])
    // no break opportunity inside a word: no wbr elsewhere, and no class that lets a word break
    expect(cell.querySelectorAll("wbr")).toHaveLength(parts.length - 1)
    expect(cell.className).not.toMatch(/break-all|break-words|\[overflow-wrap|\[word-break/)
    // the cell has a floor so it never collapses to a single column of characters (UI review defect 1)
    expect(cell.className).toContain("min-w-40")
  })

  it("a longer suite breaks after every underscore too", async () => {
    await renderMotion([row({ cipher_suite: LONG })])
    const { parts, text } = breaks(within(screen.getByRole("table")).getByText(LONG))
    expect(text).toBe(LONG)
    expect(parts).toEqual(["TLS_", "ECDHE_", "RSA_", "WITH_", "AES_", "256_", "GCM_", "SHA384"])
  })

  it("a name without an underscore has no break opportunity", async () => {
    await renderMotion([row({ cipher_suite: "ECDHE-RSA-AES128-GCM-SHA256" })])
    const cell = within(screen.getByRole("table")).getByText("ECDHE-RSA-AES128-GCM-SHA256")
    expect(cell.querySelectorAll("wbr")).toHaveLength(0)
  })

  it("the broker tables show suite names the same way", async () => {
    await renderMotion([row({ host: "k.test", port: 9093, protocol: "KAFKA-TLS", cipher_suite: LONG })])
    const cells = screen.getAllByText(LONG)
    expect(cells).toHaveLength(1)
    expect(breaks(cells[0]).parts).toEqual(["TLS_", "ECDHE_", "RSA_", "WITH_", "AES_", "256_", "GCM_", "SHA384"])
    expect(cells[0].className).not.toMatch(/break-all/)
  })

  it("keeps a protocol name such as SMTP-STARTTLS on one line", async () => {
    await renderMotion([row({ protocol: "SMTP-STARTTLS", port: 587 })])
    const name = within(screen.getByRole("table")).getByText("SMTP-STARTTLS")
    expect(name.className).toContain("xl:whitespace-nowrap")
  })
})
