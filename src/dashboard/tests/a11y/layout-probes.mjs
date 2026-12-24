// 269 D-20 / D-22, A-01 / A-03: pure layout judges for the required Axe + Console Gate's layout
// block in run-a11y.mjs. No filesystem I/O, no puppeteer and no test-runner import, same
// discipline as variant-guard.mjs, so layout-probes.test.ts can drive them with synthetic input
// and prove each judge can fail. Judges return string[] (empty = pass) with a fixed prefix.

const SIDEBAR_PREFIX = 'layout [sidebar-877]:'
const STATUS_PREFIX = 'layout [scanner-status-1440]:'

/**
 * @param {Array<{label: string, hitIsLink: boolean, navigated: boolean}>} results
 * @returns {string[]} violations, each starting with `layout [sidebar-877]:`
 */
export function judgeNavReachability(results) {
  if (!Array.isArray(results) || results.length === 0) {
    return [`${SIDEBAR_PREFIX} no sidebar links found (selector typo or nav not rendered)`]
  }
  const out = []
  for (const r of results) {
    if (!r.hitIsLink) {
      out.push(`${SIDEBAR_PREFIX} ${r.label}: hit=false (the link's centre is covered by another element)`)
    } else if (!r.navigated) {
      out.push(`${SIDEBAR_PREFIX} ${r.label}: navigated=false (clicking the link did not navigate)`)
    }
  }
  return out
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
