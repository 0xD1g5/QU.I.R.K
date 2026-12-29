// Phase 279 plan 06 (D-13, D-23): the Data in Motion tables show the severity and the cause of every row, and
// the pill beside a broker family states the worst severity on its rows. "OK" and "AT RISK" are gone.
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null }

afterEach(() => {
  cleanup()
})

const row = (over: Record<string, unknown>) => ({
  host: "b.test", port: 9093, severity: "LOW", title: "KAFKA-TLS TLS endpoint", protocol: "KAFKA-TLS",
  description: "", remediation: "", quantum_risk: "quantum-unknown", tls_version: "TLSv1.2",
  cipher_suite: "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256", plaintext_exposed: false, starttls_warning: false,
  ...over,
})

async function renderMotion(rows: unknown[]) {
  scanDataReturn = { data: { motion_findings: rows }, loading: false, error: null }
  const { MotionPage } = await import("@/pages/motion")
  return render(<MotionPage />)
}

// The scroll region only exists when the table overflows (jsdom has no layout), so the table is the handle.
const headerTexts = (region: HTMLElement) =>
  within(region).getAllByRole("columnheader").map(h => h.textContent)

describe("MotionPage rows (279 D-13, D-23)", () => {
  it("the broker table lists Finding after Protocol and shows the API title as plain text", async () => {
    await renderMotion([row({ severity: "HIGH", title: "KAFKA-TLS weak cipher suite" })])
    const region = screen.getByRole("table")
    expect(headerTexts(region)).toEqual(["Host", "Port", "Protocol", "Finding", "TLS Version", "Cipher Suite", "Status"])
    expect(within(region).getByText("KAFKA-TLS weak cipher suite")).toBeInTheDocument()
  })

  it("the email table lists Finding after Protocol and shows the API title", async () => {
    await renderMotion([row({
      protocol: "SMTPS", port: 465, severity: "MEDIUM", title: "SMTPS non-PFS cipher suite", host: "m.test",
    })])
    const region = screen.getByRole("table")
    expect(headerTexts(region)).toEqual(
      ["Port", "Protocol", "Finding", "TLS Version", "Cipher Suite", "Cert Expiry", "Quantum Risk", "Warning"],
    )
    expect(within(region).getByText("SMTPS non-PFS cipher suite")).toBeInTheDocument()
    expect(within(region).getByText("MEDIUM")).toBeInTheDocument()
  })

  it("every broker row has its severity badge before the protocol", async () => {
    await renderMotion([row({ severity: "HIGH", title: "KAFKA-TLS weak cipher suite" })])
    const region = screen.getByRole("table")
    const cell = within(region).getAllByRole("cell")[2]
    expect(cell.textContent).toBe("HIGHKAFKA-TLS")
  })

  it("a family of one HIGH weak row and one LOW row reads Worst: HIGH, in either order", async () => {
    for (const rows of [
      [row({ severity: "LOW" }), row({ port: 9094, severity: "HIGH", title: "KAFKA-TLS weak cipher suite" })],
      [row({ port: 9094, severity: "HIGH", title: "KAFKA-TLS weak cipher suite" }), row({ severity: "LOW" })],
    ]) {
      await renderMotion(rows)
      expect(screen.getByText("Worst: HIGH")).toBeInTheDocument()
      expect(screen.queryByText("Worst: LOW")).not.toBeInTheDocument()
      cleanup()
    }
  })

  it("only unconfirmed rows read Worst: INFO", async () => {
    await renderMotion([row({ severity: "INFO", title: "KAFKA-TLS TLS not confirmed", tls_version: null, cipher_suite: null })])
    expect(screen.getByText("Worst: INFO")).toBeInTheDocument()
  })

  it.each(["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"])("the pill reads Worst: %s", async (sev) => {
    await renderMotion([row({ severity: sev })])
    expect(screen.getByText(`Worst: ${sev}`)).toBeInTheDocument()
  })

  it("an unknown severity gives no pill; the other rows still do", async () => {
    await renderMotion([row({ severity: "toString" })])
    expect(screen.queryByText(/Worst:/)).not.toBeInTheDocument()
    cleanup()
    await renderMotion([row({ severity: "bogus" }), row({ port: 9094, severity: "MEDIUM" })])
    expect(screen.getByText("Worst: MEDIUM")).toBeInTheDocument()
  })

  it("the pill counts every row, not only the plaintext ones", async () => {
    // One plaintext HIGH row and one weak (non-plaintext) CRITICAL row: the worst is read from all rows.
    await renderMotion([
      row({ protocol: "KAFKA-PLAIN", severity: "HIGH", title: "KAFKA-PLAIN plaintext listener exposed", plaintext_exposed: true }),
      row({ port: 9094, severity: "CRITICAL", title: "KAFKA-TLS weak cipher suite" }),
    ])
    expect(screen.getByText("Worst: CRITICAL")).toBeInTheDocument()
  })

  it("OK and AT RISK appear nowhere, with plaintext rows or without", async () => {
    await renderMotion([row({ severity: "LOW" })])
    expect(screen.queryByText("OK")).not.toBeInTheDocument()
    expect(screen.queryByText("AT RISK")).not.toBeInTheDocument()
    cleanup()
    await renderMotion([row({ protocol: "KAFKA-PLAIN", severity: "HIGH", plaintext_exposed: true })])
    expect(screen.queryByText("OK")).not.toBeInTheDocument()
    expect(screen.queryByText("AT RISK")).not.toBeInTheDocument()
  })

  it("the family title text and the plaintext, cloud and STARTTLS markers are unchanged", async () => {
    await renderMotion([
      row({ protocol: "KAFKA-PLAIN", severity: "HIGH", title: "KAFKA-PLAIN plaintext listener exposed", plaintext_exposed: true }),
      row({ protocol: "HTTPS/AWS-SQS", host: "sqs.test", port: 443, severity: "LOW", title: "HTTPS/AWS-SQS TLS endpoint" }),
      row({ protocol: "SMTP-STARTTLS", port: 25, host: "m.test", severity: "MEDIUM",
            title: "SMTP STARTTLS susceptible to stripping (port 25)", starttls_warning: true }),
    ])
    expect(screen.getByText(/Kafka · 1 endpoint\(s\) · 1 plaintext/)).toBeInTheDocument()
    expect(screen.getByText(/☠ PLAINTEXT/)).toBeInTheDocument()
    expect(screen.getByText(/☁ AWS-SQS/)).toBeInTheDocument()
    expect(screen.getByText(/⚠ STARTTLS/)).toBeInTheDocument()
  })

  it("rows of a family are ordered by severity, then the order received", async () => {
    await renderMotion([
      row({ host: "a.test", severity: "LOW" }),
      row({ host: "b.test", severity: "HIGH", title: "KAFKA-TLS weak cipher suite" }),
      row({ host: "c.test", severity: "LOW" }),
      row({ host: "d.test", severity: "HIGH", title: "KAFKA-TLS weak cipher suite" }),
    ])
    const region = screen.getByRole("table")
    const hosts = within(region).getAllByRole("row").slice(1).map(r => within(r).getAllByRole("cell")[0].textContent)
    expect(hosts).toEqual(["b.test", "d.test", "a.test", "c.test"])
  })
})
