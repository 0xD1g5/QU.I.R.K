// 269 D-20 / D-22, A-01 / A-03: pure layout judges for the required Axe + Console Gate's layout
// block in run-a11y.mjs. No filesystem I/O, no puppeteer and no test-runner import, same
// discipline as variant-guard.mjs, so layout-probes.test.ts can drive them with synthetic input
// and prove each judge can fail. Judges return string[] (empty = pass) with a fixed prefix.

const SIDEBAR_PREFIX = 'layout [sidebar-877]:'
const STATUS_PREFIX = 'layout [scanner-status-1440]:'

/**
 * Review IN-06: when an entry carries `pathname` (the link's target) and `startPath` (the route
 * the probe loaded before clicking), a link probed from its own route is a violation: its
 * `navigated` check would pass before the click.
 * @param {Array<{label: string, hitIsLink: boolean, navigated: boolean, pathname?: string, startPath?: string}>} results
 * @returns {string[]} violations, each starting with `layout [sidebar-877]:`
 */
export function judgeNavReachability(results) {
  if (!Array.isArray(results) || results.length === 0) {
    return [`${SIDEBAR_PREFIX} no sidebar links found (selector typo or nav not rendered)`]
  }
  const out = []
  for (const r of results) {
    if (r.startPath != null && r.pathname != null && r.startPath === r.pathname) {
      out.push(`${SIDEBAR_PREFIX} ${r.label}: navigation check vacuous (probe started on ${r.pathname}, the link's own route)`)
    } else if (!r.hitIsLink) {
      out.push(`${SIDEBAR_PREFIX} ${r.label}: hit=false (the link's centre is covered by another element)`)
    } else if (!r.navigated) {
      out.push(`${SIDEBAR_PREFIX} ${r.label}: navigated=false (clicking the link did not navigate)`)
    }
  }
  return out
}

/**
 * Phase 269 review WR-04: the nav must be scrollable by a USER when it overflows. A
 * programmatic scrollIntoView also scrolls overflow:hidden containers, so a hit-test after it
 * proves only programmatic reachability; this judge fails when the nav's content overflows but
 * its computed overflow-y does not let a mouse, trackpad or keyboard user scroll it.
 * @param {{scrollHeight: number, clientHeight: number, overflowY: string}|null} m
 * @returns {string[]} violations, each starting with `layout [sidebar-877]:`
 */
export function judgeNavScrollable(m) {
  if (!m || typeof m.scrollHeight !== 'number' || typeof m.clientHeight !== 'number' || typeof m.overflowY !== 'string') {
    return [`${SIDEBAR_PREFIX} nav not found or not measurable`]
  }
  if (m.scrollHeight > m.clientHeight && !['auto', 'scroll', 'overlay'].includes(m.overflowY)) {
    return [
      `${SIDEBAR_PREFIX} nav overflows (scrollHeight ${m.scrollHeight} > clientHeight ${m.clientHeight}) but overflow-y is ${m.overflowY}, so a user cannot scroll to the links below the fold`,
    ]
  }
  return []
}

/**
 * @param {{textRight: number|null, cellScrollWidth: number|null, cellClientWidth: number|null, neighbourLeft: number|null}} m
 * @returns {string[]} violations, each starting with `layout [scanner-status-1440]:`
 */
export function judgeNoTextOverflow(m) {
  const vals = m ? [m.textRight, m.cellScrollWidth, m.cellClientWidth, m.neighbourLeft] : [null]
  if (vals.some(v => typeof v !== 'number' || Number.isNaN(v))) {
    return [`${STATUS_PREFIX} category cell not found or not measurable`]
  }
  const out = []
  if (m.cellScrollWidth > m.cellClientWidth) {
    out.push(`${STATUS_PREFIX} category text overflows its cell (scrollWidth ${m.cellScrollWidth} > clientWidth ${m.cellClientWidth})`)
  }
  if (m.textRight > m.neighbourLeft) {
    out.push(`${STATUS_PREFIX} category text overruns the detail column (text right ${m.textRight} > detail left ${m.neighbourLeft})`)
  }
  return out
}
