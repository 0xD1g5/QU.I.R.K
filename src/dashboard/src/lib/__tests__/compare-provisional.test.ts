import { describe, it, expect } from "vitest"
import { compareProvisionalText, compareProvisionalEmpty } from "../compare-provisional"

describe("compareProvisionalText (268 D-09)", () => {
  it("returns null when both sides are complete", () => {
    expect(compareProvisionalText("complete", "complete")).toBeNull()
  })

  it("writes the incomplete-B body with the before-it-stopped suffix", () => {
    const t = compareProvisionalText("complete", "incomplete")
    expect(t?.title).toBe("Comparison is provisional")
    expect(t?.body).toBe(
      "Scan B is incomplete: it did not finish, so its score, subscores and counts are withheld. The finding and endpoint lists below are provisional: they show only what was recorded before it stopped.",
    )
    expect(t?.emptySuffix).toBe(" before it stopped")
  })

  it("writes the running-A body with the so-far suffix", () => {
    const t = compareProvisionalText("running", "complete")
    expect(t?.body).toBe(
      "Scan A is still running, so its score, subscores and counts are withheld. The finding and endpoint lists below are provisional: they show only what has been recorded so far.",
    )
    expect(t?.emptySuffix).toBe(" so far")
  })

  it("covers both-incomplete, both-running and mixed combinations", () => {
    expect(compareProvisionalText("incomplete", "incomplete")?.body).toContain(
      "Scans A and B are incomplete: neither finished",
    )
    expect(compareProvisionalText("incomplete", "incomplete")?.emptySuffix).toBe(" before it stopped")
    expect(compareProvisionalText("running", "running")?.body).toContain(
      "Scans A and B are still running",
    )
    const mixed = compareProvisionalText("running", "incomplete")
    expect(mixed?.body).toContain("Scan B is incomplete (it did not finish) and Scan A is still running")
    expect(mixed?.emptySuffix).toBe(" so far")
  })

  it("builds the qualified empty lines", () => {
    expect(compareProvisionalEmpty("added", " before it stopped")).toBe(
      "No added findings in what these scans recorded before it stopped.",
    )
    expect(compareProvisionalEmpty("only_in_b", " so far")).toBe(
      "No endpoints only in Scan B in what these scans recorded so far.",
    )
  })
})
