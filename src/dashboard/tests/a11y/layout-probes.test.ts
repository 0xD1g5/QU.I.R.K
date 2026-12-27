/**
 * Synthetic can-fail probe for layout-probes.mjs (Phase 269-06, A-01 / A-03).
 *
 * Synthetic input, no filesystem I/O. All nodes are green by design: they assert the injected
 * failures ARE caught. Live RED evidence belongs in the plan SUMMARY, not here.
 */
import { describe, it, expect } from "vitest"
import { judgeNavReachability, judgeNavScrollable, judgeNoTextOverflow } from "./layout-probes.mjs"

const good = [
  { label: "Executive", hitIsLink: true, navigated: true },
  { label: "Sensors", hitIsLink: true, navigated: true },
]

describe("judgeNavReachability (269-06) -- synthetic input", () => {
  it("all-good input has no violations", () => {
    expect(judgeNavReachability(good)).toEqual([])
  })

  it("a link whose centre is covered is one violation naming it", () => {
    const v = judgeNavReachability([good[0], { label: "Sensors", hitIsLink: false, navigated: true }])
    expect(v).toHaveLength(1)
    expect(v[0].startsWith("layout [sidebar-877]:")).toBe(true)
    expect(v[0]).toContain("Sensors")
    expect(v[0]).toContain("hit=false")
  })

  it("a link that does not navigate is one violation naming it", () => {
    const v = judgeNavReachability([{ label: "Trends", hitIsLink: true, navigated: false }, good[1]])
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("Trends")
    expect(v[0]).toContain("navigated=false")
  })

  it("control-shaped input (navigated true, one hit=false) goes red on hit-testing alone", () => {
    const v = judgeNavReachability([
      { label: "Executive", hitIsLink: true, navigated: true },
      { label: "Sensors", hitIsLink: false, navigated: true },
    ])
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("Sensors")
    expect(v[0]).toContain("hit=false")
  })

  it("an empty list is a violation, so a selector typo cannot pass vacuously", () => {
    const v = judgeNavReachability([])
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("no sidebar links found")
  })
})

// Phase 269 review WR-04 / IN-06: user reachability, not only programmatic reachability.
describe("judgeNavScrollable (269 review WR-04) -- synthetic input", () => {
  it("an overflowing nav with overflow-y auto or scroll passes", () => {
    expect(judgeNavScrollable({ scrollHeight: 900, clientHeight: 500, overflowY: "auto" })).toEqual([])
    expect(judgeNavScrollable({ scrollHeight: 900, clientHeight: 500, overflowY: "scroll" })).toEqual([])
  })

  it.each(["hidden", "visible", "clip"])("an overflowing nav with overflow-y %s is one violation", (overflowY) => {
    const v = judgeNavScrollable({ scrollHeight: 900, clientHeight: 500, overflowY })
    expect(v).toHaveLength(1)
    expect(v[0].startsWith("layout [sidebar-877]:")).toBe(true)
    expect(v[0]).toContain(`overflow-y is ${overflowY}`)
  })

  it("a nav that does not overflow passes whatever its overflow-y", () => {
    expect(judgeNavScrollable({ scrollHeight: 500, clientHeight: 500, overflowY: "hidden" })).toEqual([])
  })

  it("a missing measurement is a violation, never a pass", () => {
    const v = judgeNavScrollable(null)
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("nav not found or not measurable")
  })
})

describe("judgeNavReachability vacuous navigation (269 review IN-06) -- synthetic input", () => {
  it("a link probed from its own route is a violation, so navigated cannot pass before the click", () => {
    const v = judgeNavReachability([
      { label: "Executive", pathname: "/", startPath: "/", hitIsLink: true, navigated: true },
    ])
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("Executive")
    expect(v[0]).toContain("vacuous")
  })

  it("a link probed from another route passes", () => {
    expect(
      judgeNavReachability([{ label: "Executive", pathname: "/", startPath: "/findings", hitIsLink: true, navigated: true }]),
    ).toEqual([])
  })
})

describe("judgeNoTextOverflow (269-06) -- synthetic input", () => {
  const ok = { textRight: 100, cellScrollWidth: 112, cellClientWidth: 112, neighbourLeft: 124 }

  it("text inside its cell and short of the neighbour passes", () => {
    expect(judgeNoTextOverflow(ok)).toEqual([])
  })

  it("scrollWidth beyond clientWidth is one overflow violation", () => {
    const v = judgeNoTextOverflow({ ...ok, cellScrollWidth: 140 })
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("category text overflows its cell")
    expect(v[0].startsWith("layout [scanner-status-1440]:")).toBe(true)
  })

  it("text right edge past the detail cell's left edge is one overrun violation", () => {
    const v = judgeNoTextOverflow({ ...ok, textRight: 130 })
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("category text overruns the detail column")
  })

  it("missing measurements are a violation, never a pass", () => {
    const v = judgeNoTextOverflow({ textRight: null, cellScrollWidth: null, cellClientWidth: null, neighbourLeft: null })
    expect(v).toHaveLength(1)
    expect(v[0]).toContain("category cell not found")
  })
})
