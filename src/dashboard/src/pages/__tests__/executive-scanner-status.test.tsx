// Phase 235.1 Plan 04 (SRCSCAN-01 / D-06) — ScannerStatusCard labels a
// missing_binary partial failure "Skipped", never "Partial". The card is
// rendered directly (no ExecutivePage), so no fetchApi call can go un-mocked.
import { describe, it, expect } from "vitest"
import { render, screen } from "@testing-library/react"
import { ScannerStatusCard } from "../executive"
import type { PartialFailureEntry } from "@/types/api"
import { humanSkipCategory } from "@/lib/coverage-reason"

function entry(error_category: string): PartialFailureEntry {
  return {
    stage: "source_scanning",
    scanner: "semgrep",
    error_category,
    error_message: "tool unavailable",
    endpoint_count: 0,
  }
}

describe("ScannerStatusCard skip classification", () => {
  it("labels a missing_binary failure Skipped and never Partial", () => {
    render(<ScannerStatusCard failures={[entry("missing_binary")]} />)
    expect(screen.getByLabelText("status: Skipped")).toBeInTheDocument()
    expect(screen.queryByLabelText("status: Partial")).not.toBeInTheDocument()
  })

  it("still labels a missing_extra failure Skipped (regression guard)", () => {
    render(<ScannerStatusCard failures={[entry("missing_extra")]} />)
    expect(screen.getByLabelText("status: Skipped")).toBeInTheDocument()
  })

  it("labels each 235.3 advisory category Skipped and never Partial", () => {
    for (const cat of ["internal_target_refused", "auth_failed", "missing_credentials", "targets_unreachable"]) {
      const { unmount } = render(<ScannerStatusCard failures={[entry(cat)]} />)
      expect(screen.getByLabelText("status: Skipped")).toBeInTheDocument()
      expect(screen.queryByLabelText("status: Partial")).not.toBeInTheDocument()
      unmount()
    }
  })

  it("labels an unexpected_response failure Skipped and never Partial", () => {
    // Phase 238 D-36: executive.tsx reads the TS advisory-category list.
    render(<ScannerStatusCard failures={[entry("unexpected_response")]} />)
    expect(screen.getByLabelText("status: Skipped")).toBeInTheDocument()
    expect(screen.queryByLabelText("status: Partial")).not.toBeInTheDocument()
  })

  it("does not label a target_unanswered failure Skipped", () => {
    render(<ScannerStatusCard failures={[entry("target_unanswered")]} />)
    expect(screen.queryByLabelText("status: Skipped")).not.toBeInTheDocument()
    expect(screen.getByLabelText("status: Partial")).toBeInTheDocument()
  })

  // Phase 269-06 (D-22 / U-06): the category cell shows plain words, wraps, and keeps the raw token in title.
  it("renders the category in plain words that wrap, with the raw token only in title", () => {
    render(<ScannerStatusCard failures={[entry("targets_unreachable")]} />)
    const words = humanSkipCategory("targets_unreachable")
    const cell = screen.getByText(words)
    expect(words).not.toBe("targets_unreachable")
    expect(cell).toHaveAttribute("title", "targets_unreachable")
    expect(screen.queryByText("targets_unreachable")).not.toBeInTheDocument()
    for (const c of ["whitespace-normal", "break-words", "w-28"]) expect(cell.className).toContain(c)
  })
})
