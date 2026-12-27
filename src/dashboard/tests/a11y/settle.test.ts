import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it } from "vitest"
// @ts-expect-error -- plain .mjs harness module without type declarations
import { runningFiniteAnimations, waitForAnimationsSettled } from "./settle.mjs"

const anim = (playState: string, endTime: number) => ({
  playState,
  effect: { getComputedTiming: () => ({ endTime }) },
})
const docWith = (...a: unknown[]) => ({ getAnimations: () => a })

describe("a11y settle: axe never samples a colour mid-transition (261016)", () => {
  it("reports a running finite transition as unsettled", () => {
    expect(runningFiniteAnimations(docWith(anim("running", 150)))).toHaveLength(1)
  })

  it("ignores infinite and ended animations so a loading skeleton cannot hang the sweep", () => {
    const doc = docWith(anim("running", Infinity), anim("finished", 150), anim("paused", 150))
    expect(runningFiniteAnimations(doc)).toHaveLength(0)
  })

  it("returns false when the page never settles, so the caller can fail the route", async () => {
    const page = { waitForFunction: () => Promise.reject(new Error("timeout")) }
    expect(await waitForAnimationsSettled(page)).toBe(false)
  })

  it("settles before every axe scan in the harness", () => {
    const src = readFileSync(resolve(process.cwd(), "tests/a11y/run-a11y.mjs"), "utf8")
    const lines = src.split("\n")
    const scans = lines.flatMap((l, i) => (l.includes("new AxePuppeteer(") ? [i] : []))
    expect(scans.length).toBeGreaterThanOrEqual(2)
    for (const i of scans) {
      expect(lines.slice(Math.max(0, i - 6), i).join("\n")).toContain("requireSettled(")
    }
  })
})
