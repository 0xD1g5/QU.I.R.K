import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"

vi.mock("@/hooks/useScanData", () => ({ useScanData: () => ({ data: { findings: [] }, loading: false, error: null }) }))

afterEach(cleanup)

describe("Findings empty state (251 UI review)", () => {
  it("links New Scan to /scan/new and keeps the quirk --config copy", async () => {
    const { FindingsPage } = await import("@/pages/findings")
    render(<MemoryRouter><FindingsPage /></MemoryRouter>)
    const link = screen.getByRole("link", { name: "New Scan" })
    expect(link.getAttribute("href")).toBe("/scan/new")
    expect(document.body.textContent).toContain("run quirk --config FILE from a terminal")
  })
})
