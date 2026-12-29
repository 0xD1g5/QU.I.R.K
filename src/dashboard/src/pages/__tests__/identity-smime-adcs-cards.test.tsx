import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { BROKER_PROTOCOLS, matchesProtocolFilter } from "@/lib/finding-protocols"

// Phase 256 D-10 / D-22: S/MIME and AD CS identity cards, and the BROKER protocol filter.

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null }

const finding = (protocol: string, severity: string, title = "t") => ({
  protocol, severity, title, host: "h.example", port: 443, algorithm: "RSA-1024",
  description: "", remediation: "", quantum_risk: "",
})

function cardFor(label: string): HTMLElement {
  const heading = screen.getByText(label)
  const card = heading.closest('[class*="rounded-xl"]')
  expect(card).not.toBeNull()
  return card as HTMLElement
}

afterEach(() => {
  cleanup()
})

describe("IdentityPage — S/MIME and AD CS cards (Phase 256 D-10)", () => {
  it("renders six cards in PROTOCOLS order", async () => {
    scanDataReturn = { data: { identity_findings: [] }, loading: false, error: null }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    const grid = cardFor("Kerberos").parentElement as HTMLElement
    const titles = Array.from(grid.children).map(
      (c) => (c.firstElementChild?.firstElementChild?.textContent ?? "").trim(),
    )
    expect(titles).toEqual(["Kerberos", "SAML/OIDC", "JWT/JWKS", "DNSSEC", "S/MIME", "AD CS"])
  })

  // Phase 279 D-01/D-02: the title is cited by docs/UAT-SERIES.md and stays, but the status rule is
  // no longer "unchanged": a MEDIUM card reads Needs Review, not Clean (identity-card-labels-279 owns the rules).
  it("counts SMIME and ADCS findings on their own cards with the unchanged status rule", async () => {
    scanDataReturn = {
      data: { identity_findings: [finding("SMIME", "HIGH"), finding("ADCS", "MEDIUM"), finding("ADCS", "INFO")] },
      loading: false, error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    const smime = cardFor("S/MIME")
    expect(within(smime).getByText("1")).toBeInTheDocument()
    expect(within(smime).getByText("At Risk")).toBeInTheDocument()
    const adcs = cardFor("AD CS")
    expect(within(adcs).getByText("2")).toBeInTheDocument()
    // Phase 279 D-02: the worst finding is MEDIUM, so the card reads Needs Review (it read Clean).
    expect(within(adcs).getByText("Needs Review")).toBeInTheDocument()
    expect(within(adcs).queryByText("Clean")).not.toBeInTheDocument()
  })

  it("reads smime_scanning and adcs_scanning coverage for the empty cards", async () => {
    const phases = [
      { phase_name: "smime_scanning", label: "S/MIME", status: "ran", reason: null, detail: null, duration_sec: 1 },
      { phase_name: "adcs_scanning", label: "AD CS", status: "skipped", reason: "internal-target-refused", detail: null, duration_sec: null },
    ]
    scanDataReturn = {
      data: { identity_findings: [], coverage: { recorded: true, ran: 1, skipped: 1, phases } },
      loading: false, error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    expect(within(cardFor("S/MIME")).getByText("Ran")).toBeInTheDocument()
    expect(within(cardFor("AD CS")).getByText("Skipped")).toBeInTheDocument()
  })
})

describe("Findings protocol filter — BROKER grouping (Phase 256 D-22)", () => {
  it("BROKER_PROTOCOLS lists the eight broker labels", () => {
    expect([...BROKER_PROTOCOLS].sort()).toEqual([
      "AMQP-PLAIN", "AMQPS", "AMQPS/Azure-ServiceBus", "HTTPS/AWS-SQS",
      "KAFKA-PLAIN", "KAFKA-TLS", "REDIS-PLAIN", "REDIS-TLS",
    ])
  })

  it("matchesProtocolFilter groups brokers and keeps everything else exact", () => {
    expect(matchesProtocolFilter("KAFKA-TLS", "BROKER")).toBe(true)
    expect(matchesProtocolFilter("AMQPS", "BROKER")).toBe(true)
    expect(matchesProtocolFilter("TLS", "BROKER")).toBe(false)
    expect(matchesProtocolFilter("TLS", "ALL")).toBe(true)
    expect(matchesProtocolFilter("SMIME", "SMIME")).toBe(true)
    expect(matchesProtocolFilter("SMIME", "ADCS")).toBe(false)
    expect(matchesProtocolFilter("AMQPS", "TLS")).toBe(false)
    // Phase 279 D-07: the catch-all takes what no option lists, and nothing else.
    expect(matchesProtocolFilter(undefined, "OTHER")).toBe(true)
    expect(matchesProtocolFilter("FOO-NEW", "OTHER")).toBe(true)
    expect(matchesProtocolFilter("KAFKA-TLS", "OTHER")).toBe(false)
  })

  it("choosing BROKER in the page shows broker rows and hides a TLS row", async () => {
    const mk = (id: number, host: string, protocol: string) => ({
      id, host, port: 443, severity: "HIGH", title: "f" + id, protocol,
    })
    scanDataReturn = {
      data: { findings: [mk(1, "k.example.com", "KAFKA-TLS"), mk(2, "a.example.com", "AMQPS"), mk(3, "t.example.com", "TLS")] },
      loading: false, error: null,
    }
    const user = userEvent.setup()
    const { FindingsPage } = await import("@/pages/findings")
    render(<FindingsPage />)
    await user.click(screen.getByRole("combobox", { name: "Filter by protocol" }))
    const opts = await screen.findAllByRole("option")
    await user.click(opts.find((o) => o.textContent === "Brokers")!)
    expect(screen.getByText("k.example.com")).toBeInTheDocument()
    expect(screen.getByText("a.example.com")).toBeInTheDocument()
    expect(screen.queryByText("t.example.com")).toBeNull()
  })
})
