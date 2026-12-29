// Phase 279 plan 10: the Finding column (plan 06) made the email table 67 px wider than the content area of a 1280 px
// window, so its Warning column sat behind a sideways scroll bar. A cipher suite name is one unbreakable word, so the
// Cipher Suite cell may break inside it and give the width back. jsdom has no layout: the class is the handle, and
// the real width was measured in a browser (279-evidence/visual).
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup, within } from "@testing-library/react"

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null }

afterEach(() => {
  cleanup()
})

describe("MotionPage email table width (279-10)", () => {
  it("the cipher suite cell of an email row can break inside the suite name", async () => {
    scanDataReturn = {
      data: {
        motion_findings: [{
          host: "m.test", port: 465, severity: "HIGH", title: "SMTPS weak cipher suite", protocol: "SMTPS",
          description: "", remediation: "", quantum_risk: "quantum-vulnerable", tls_version: "TLSv1.2",
          cipher_suite: "TLS_RSA_WITH_AES_128_CBC_SHA", plaintext_exposed: false, starttls_warning: false,
        }],
      },
      loading: false,
      error: null,
    }
    const { MotionPage } = await import("@/pages/motion")
    render(<MotionPage />)
    const region = screen.getByRole("table")
    const cell = within(region).getByText("TLS_RSA_WITH_AES_128_CBC_SHA")
    expect(cell.className).toContain("break-all")
  })
})
