import { describe, it, expect, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/react"
import { LifecycleEventList } from "../LifecycleEventList"
import { VendorTrendList } from "../VendorTrendList"

// Phase 262 D-08 — the optional heading prop scopes the h2 to the fleet while
// every caller that omits it keeps the original text.

afterEach(() => cleanup())

function h2Text(container: HTMLElement): string | null | undefined {
  return container.querySelector("h2")?.textContent
}

describe("list heading prop", () => {
  it("LifecycleEventList keeps its default heading when no heading prop is passed", () => {
    const { container } = render(<LifecycleEventList events={[]} hasPriorScan={true} />)
    expect(h2Text(container)).toBe("Recent Lifecycle Changes")
  })

  it("LifecycleEventList renders the heading prop in its h2", () => {
    const { container } = render(
      <LifecycleEventList events={[]} hasPriorScan={true} heading="Fleet-wide recent lifecycle changes" />,
    )
    expect(h2Text(container)).toBe("Fleet-wide recent lifecycle changes")
    expect(container.querySelectorAll("h2")).toHaveLength(1)
  })

  it("VendorTrendList keeps its default heading when no heading prop is passed", () => {
    const { container } = render(<VendorTrendList events={[]} />)
    expect(h2Text(container)).toBe("Vendor PQC Status Trends")
  })

  it("VendorTrendList renders the heading prop in its h2", () => {
    const { container } = render(
      <VendorTrendList events={[]} heading="Fleet-wide vendor PQC status trends" />,
    )
    expect(h2Text(container)).toBe("Fleet-wide vendor PQC status trends")
    expect(container.querySelectorAll("h2")).toHaveLength(1)
  })
})
