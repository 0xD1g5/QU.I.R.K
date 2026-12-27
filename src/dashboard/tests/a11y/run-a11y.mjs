/**
 * run-a11y.mjs — A11y + console-capture test harness for QU.I.R.K. dashboard
 *
 * Usage:
 *   npm run a11y:check           — diff mode (exits 1 on new violations or unallowlisted console)
 *   npm run a11y:baseline        — update-baselines mode (writes baseline JSON for each route)
 *   npm run a11y:check:empty     — run against empty-state fixture variant
 *   npm run a11y:check:loading   — run against loading-state fixture variant
 *
 * Environment:
 *   VITE_A11Y_FIXTURE=1          — activates the Vite middleware that serves fixture JSON
 *   VITE_A11Y_FIXTURE_VARIANT    — optional: "empty" or "loading"
 *   PUPPETEER_EXECUTABLE_PATH    — fallback Chrome path if system Chrome not found
 *
 * Chrome-pinning status (Phase 185 D-06/D-07/D-08/D-09; supersedes Phase 165 D-04's
 * jitter-tolerance justification, named here rather than hidden):
 *   - In CI, the Chrome binary used for the a11y gate and baseline regeneration is PINNED
 *     to a concrete version (`chrome-version: '152.0.7977.82'`) in
 *     `.github/workflows/dashboard-quality.yml` per Phase 185 D-07, mechanically guarded
 *     by `pinned-deps.test.ts` per D-09 so it cannot silently drift back to a floating
 *     channel or disagree between jobs.
 *   - Locally, this harness still resolves Chrome via
 *     `puppeteer.launch({ channel: 'chrome' })`, falling back to
 *     `PUPPETEER_EXECUTABLE_PATH`, and remains DELIBERATELY unpinned per D-08 — local runs
 *     are diagnostic-only after Phase 185 and are never the source of a committed
 *     baseline, so contributors are not required to obtain a specific Chrome build.
 *   - AMENDED by Phase 216 HARNESS-03 (216-CONTEXT.md D-11), narrowing rather than
 *     reversing the claim above: exact-integer counts remain the DEFAULT for every baseline
 *     entry — this paragraph's zero-tolerance claim still holds for any entry without a
 *     declared range. Tolerance is now OPT-IN and PER-ENTRY via a `countRange: [floor,
 *     ceiling]` field on a baseline entry (see `baseline-diff.mjs`'s `compareToBaseline`).
 *   - Reason: `scrollable-region-focusable` on `/data-at-rest` is render-dependent (font
 *     metrics / overflow resolution differ between macOS and the pinned Linux Chrome), which
 *     produced a real recorded disagreement — baseline `1` locally vs `2` on CI, hand-bumped
 *     in Phase 177-07 (see `.planning/todos/completed/a11y-baseline-environment-mismatch.md`).
 *     The CI pin above makes a zero-tolerance comparison sound BETWEEN CI RUNS; it does not
 *     make a local run agree with CI, which is what this one entry needed.
 *   - A global tolerance band was REJECTED (D-10): the resolved todo above warns in writing
 *     that "a loose tolerance could hide a real regression", and a global band would apply
 *     that risk to every baseline to fix one entry. The range stays opt-in and per-entry.
 *   - The stale-entry leg ("count is BELOW baseline — Baseline is stale") still fires against
 *     a declared range's LOWER bound (D-12) — a range is not a one-way ratchet in the wrong
 *     direction.
 *   - RETIRED by Phase 219 (KBD-01, 219-03, CI run 36795176372): `components/ui/table.tsx`
 *     gained conditional `tabIndex`/`role`/`aria-label` on its scroll wrapper (applied only
 *     while actually overflowing), and `scrollable-region-focusable` withdrew outright across
 *     every route and fixture variant — the render-dependence this range existed to absorb no
 *     longer produces any violation to range. The `countRange` field itself (the opt-in,
 *     per-entry mechanism in `baseline-diff.mjs`'s `compareToBaseline`) remains available for a
 *     future render-dependent entry; no committed baseline currently declares one.
 *   - 221 D-02 (preview lifecycle): the `npm -> sh -> vite` chain orphans the vite grandchild on
 *     Linux when only the npm pid is signalled, so every sweep after the first measured sweep
 *     1's default-variant server (CI run 36881093817: "Preview ready" 15-19 ms after the
 *     previous sweep's). The preview is therefore spawned detached in its own process group
 *     and the whole group is killed (SIGTERM, escalating to SIGKILL); `--strictPort` refuses a
 *     silent port hop; a pre-spawn free-port check, a post-shutdown free-port assertion and the
 *     /__a11y-variant identity sentinel together make "the server this sweep measured is the
 *     server it spawned" checkable rather than assumed.
 *   - The axe rule definitions come from `axe-core` 4.11.4, pinned only indirectly through
 *     `@axe-core/puppeteer`'s exact version pin in package.json.
 */

import { readFileSync, writeFileSync, existsSync } from 'node:fs'
import { spawn, execFileSync } from 'node:child_process'
import { createConnection } from 'node:net'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import puppeteer from 'puppeteer-core'
import { AxePuppeteer } from '@axe-core/puppeteer'
import { buildBaselineEntries, compareToBaseline, resolveVariant, resolveTheme, baselineFilename } from './baseline-diff.mjs'
import { renderStateViolations, requiredEmptyWitnesses, DEFAULT_LOADING_SELECTOR } from './variant-guard.mjs'
import { matchHandler } from './fixture-handlers.mjs'
import { judgeNavReachability, judgeNavScrollable, judgeNoTextOverflow } from './layout-probes.mjs'
import { SETTLE_TIMEOUT_MS, waitForAnimationsSettled } from './settle.mjs'

const __filename = fileURLToPath(import.meta.url)
const __dirname = dirname(__filename)
// Harness runs from src/dashboard/, so resolve relative to tests/a11y/
const DASHBOARD_DIR = resolve(__dirname, '../..')
const A11Y_DIR = __dirname

const UPDATE_BASELINES = process.argv.includes('--update-baselines')
// D-15/D-16: baseline filenames are variant-aware (baseline-{slug}-{variant}.json), so the
// empty and loading fixture variants each hold their own baseline data. A missing baseline
// file is a deliberate hard error, not a silent empty-violations fallback — that silent
// fallback was the actual defect that made the empty-state CI gate a no-op.
const VARIANT = resolveVariant(process.env)
console.log(`[a11y] Fixture variant: ${VARIANT}`)
// 216 D-01/D-02: the theme dimension, named explicitly at the choke point rather than left
// implicit. No sweep-behaviour change here — THEME resolves to 'dark' with no env set, so an
// unset A11Y_THEME run stays byte-equivalent to before this plan apart from filenames.
const THEME = resolveTheme(process.env)
console.log(`[a11y] Theme: ${THEME}`)

// 216 D-03: light is swept for the default fixture variant only. `empty` renders
// EmptyStateCard and `loading` renders skeletons — neither emits a badge variant, so a light
// sweep there would carry no signal (the existing VARIANT !== 'default' interaction skip
// below is the same rationale, applied here to the whole run rather than one section of it).
// A silent skip here would be indistinguishable from a broken invocation — this harness's own
// idiom is that skips are logged, never silent — so this refuses loudly and exits before the
// preview server or browser are even started.
if (THEME !== 'dark' && VARIANT !== 'default') {
  console.error(
    `[a11y] REFUSED: theme=${THEME} is only swept for the default fixture variant (216 D-03) — ` +
      `the empty variant renders EmptyStateCard and loading renders skeletons, neither of which ` +
      `emits a badge variant`,
  )
  process.exit(1)
}

// 216 D-01: the harness-side literal copy of the app's localStorage theme key
// (src/components/theme-context.ts's THEME_STORAGE_KEY). This file is `.mjs` and cannot
// import from the app's `.ts` module, so the literal is duplicated deliberately;
// theme-sweep-contract.test.ts mechanically asserts the two copies stay equal (D-01).
const THEME_STORAGE_KEY = 'quirk-ui-theme'

const PREVIEW_PORT = 4173
const PREVIEW_HOST = 'localhost'
const CONNECT_TIMEOUT_MS = 30_000
const CONNECT_POLL_MS = 250
// 221 WR-12: bound on the empty-leg witness-count condition wait.
const EMPTY_WITNESS_WAIT_MS = 10_000

// Read config files
const ROUTES = JSON.parse(readFileSync(resolve(A11Y_DIR, 'routes.json'), 'utf8'))
const allowlistRaw = JSON.parse(readFileSync(resolve(DASHBOARD_DIR, 'tests/console-allowlist.json'), 'utf8'))
const ALLOWLIST_REGEXES = allowlistRaw.entries.map(e => new RegExp(e.pattern))

// --- Helper: wait for TCP port to accept connections ---
// 261016: a scan taken mid-transition measures a colour no user rests on. Never settling is a
// failure, not a skip: scanning anyway would bring the flake back silently.
async function requireSettled(page, slug) {
  if (await waitForAnimationsSettled(page)) return
  console.error(`[a11y] FAIL [${slug}]: animations still running after ${SETTLE_TIMEOUT_MS}ms, colours are not stable to scan`)
  exitCode = 1
}

function waitForPort(host, port, timeoutMs) {
  return new Promise((resolveP, rejectP) => {
    const deadline = Date.now() + timeoutMs
    function attempt() {
      const socket = createConnection({ host, port })
      socket.on('connect', () => { socket.destroy(); resolveP() })
      socket.on('error', () => {
        socket.destroy()
        if (Date.now() >= deadline) {
          rejectP(new Error(`Timed out waiting for ${host}:${port} after ${timeoutMs}ms`))
        } else {
          setTimeout(attempt, CONNECT_POLL_MS)
        }
      })
    }
    attempt()
  })
}

// --- Spawn vite preview with fixture env ---
const previewEnv = {
  ...process.env,
  VITE_A11Y_FIXTURE: '1',
}

// Build first if dist is missing
const distIndex = resolve(DASHBOARD_DIR, '../../quirk/dashboard/static/index.html')
if (!existsSync(distIndex)) {
  console.log('[a11y] Build artifacts missing — running npm run build...')
  const buildProc = spawn('npm', ['run', 'build'], {
    cwd: DASHBOARD_DIR,
    stdio: 'inherit',
    env: process.env,
  })
  await new Promise((res, rej) => {
    buildProc.on('close', code => code === 0 ? res() : rej(new Error(`Build failed (exit ${code})`)))
  })
}

// 221 D-02: refuse to sweep when something already answers on the port. A stale preview left
// by a previous sweep would otherwise be measured instead of the server this run spawns.
function assertPortFree(host, port) {
  return new Promise(resolveP => {
    const socket = createConnection({ host, port })
    socket.on('connect', () => { socket.destroy(); resolveP(false) })
    socket.on('error', () => { socket.destroy(); resolveP(true) })
  })
}
if (!(await assertPortFree(PREVIEW_HOST, PREVIEW_PORT))) {
  console.error(
    `[a11y] FAIL: port ${PREVIEW_PORT} already answers before this sweep spawned its own preview — stale server from a previous sweep? (221 D-02)`,
  )
  process.exit(1)
}

console.log('[a11y] Starting vite preview with VITE_A11Y_FIXTURE=1...')
const previewProc = spawn('npm', ['run', 'preview', '--', '--port', String(PREVIEW_PORT), '--strictPort'], {
  cwd: DASHBOARD_DIR,
  stdio: ['ignore', 'pipe', 'pipe'],
  env: previewEnv,
  detached: true,
})
previewProc.stderr.on('data', d => process.stderr.write(d))
// 221 IN-01: with --strictPort vite never hops ports; a busy port makes it exit with an error,
// which the 'exit' listener below reports immediately.
previewProc.stdout.on('data', d => process.stdout.write(d))

// 221 WR-04: exit status is declared before any shutdown path can assign it (no TDZ on early exit).
let exitCode = 0
let shuttingDown = false
let browser
// 221 WR-04: the preview runs detached in its own process group, so a harness killed without
// running its 'exit' handlers (SIGKILL, OOM, CI step timeout) leaves vite orphaned on the port.
// Log the group id so a CI always() step can reap it (`kill -- -<pgid>` / `pkill -g <pgid>`).
console.log(`[a11y] preview process group: ${previewProc.pid}`)
previewProc.on('error', e => {
  console.error(`[a11y] FAIL: preview spawn failed: ${e.message}`)
  process.exit(1)
})
previewProc.on('exit', (code, sig) => {
  if (!shuttingDown) {
    console.error(`[a11y] FAIL: preview exited early (${code ?? sig}) — e.g. a --strictPort refusal`)
    process.exit(1)
  }
})

// Ensure preview is killed on exit
// 221 D-02: signal the whole process group (negative pid), not just the npm wrapper.
// Synchronous so it is safe inside process.on('exit').
function cleanup() {
  if (previewProc.pid) {
    try { process.kill(-previewProc.pid, 'SIGTERM') } catch {}
  }
}

// 221 D-02: normal-end shutdown that proves the port was actually released.
async function waitForPortFree(timeoutMs) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (await assertPortFree(PREVIEW_HOST, PREVIEW_PORT)) return true
    await new Promise(r => setTimeout(r, 100))
  }
  return await assertPortFree(PREVIEW_HOST, PREVIEW_PORT)
}
async function shutdownPreview() {
  shuttingDown = true
  cleanup()
  if (!(await waitForPortFree(3_000))) {
    if (previewProc.pid) {
      try { process.kill(-previewProc.pid, 'SIGKILL') } catch {}
    }
    await waitForPortFree(2_000)
  }
  if (!(await assertPortFree(PREVIEW_HOST, PREVIEW_PORT))) {
    console.error(
      `[a11y] FAIL: preview server still listening on ${PREVIEW_PORT} after group SIGKILL — next sweep would measure a stale server (221 D-02)`,
    )
    exitCode = 1
  } else {
    console.log(`[a11y] Preview shut down; port ${PREVIEW_PORT} free`)
  }
}
// 221 WR-04: every exit path goes through the same async teardown as the normal end (browser
// close, group SIGTERM escalating to SIGKILL, port-release proof). The synchronous `cleanup` on
// 'exit' stays as a last resort for paths that bypass this (uncaught exceptions).
// 221 WR-10: ONE idempotent teardown. The latch is set synchronously, before any await, so the
// preview's early-exit listener cannot misreport a teardown-in-progress as a --strictPort
// refusal, and a signal racing the route loop's own catch/finally joins the same teardown
// instead of starting a second one that polls the same port and decides the exit status.
// 221 WR-11: puppeteer's browser.close() has no timeout; a wedged Chrome (hung renderer, stuck
// CDP Browser.close) must never keep the teardown from reaching the preview group kill.
const BROWSER_CLOSE_TIMEOUT_MS = 3_000
async function closeBrowserBounded() {
  if (!browser) return
  let timer
  const closed = await Promise.race([
    browser.close().then(() => true, () => true),
    new Promise(r => { timer = setTimeout(() => r(false), BROWSER_CLOSE_TIMEOUT_MS) }),
  ])
  clearTimeout(timer)
  if (!closed) {
    console.error(`[a11y] browser.close() did not resolve in ${BROWSER_CLOSE_TIMEOUT_MS}ms; killing Chrome and continuing to the preview teardown (221 WR-11)`)
    try { browser.process()?.kill('SIGKILL') } catch {}
  }
}
let teardownPromise = null
function teardown() {
  if (!teardownPromise) {
    shuttingDown = true
    teardownPromise = (async () => {
      await closeBrowserBounded()
      await shutdownPreview()
    })()
  }
  return teardownPromise
}
// 221 WR-10: the FIRST abort's status wins (a signal's 130/143 is never overwritten by a later
// in-loop exit 1), and every exit after teardown reads it.
let abortCode = null
async function abort(code) {
  if (abortCode === null) abortCode = code
  await teardown()
  process.exit(abortCode)
}
process.on('exit', () => { shuttingDown = true; cleanup() })
// 221 WR-11: on a signal, the preview group is signalled SYNCHRONOUSLY first (before any
// await), so nothing the browser does can keep vite on the port. A SECOND signal while the
// teardown is still running forces the synchronous path: SIGKILL the preview group, then exit
// with the first signal's status. Without this, repeated Ctrl-C/SIGTERM only re-awaited the same
// close (puppeteer's own handlers are disabled), and the only way out was a SIGKILL of the
// harness, which skips every exit handler and orphans vite on 4173.
function onSignal(code) {
  if (abortCode !== null) {
    console.error(`[a11y] second signal during teardown; SIGKILL preview group ${previewProc.pid} and exit ${abortCode} (221 WR-11)`)
    if (previewProc.pid) {
      try { process.kill(-previewProc.pid, 'SIGKILL') } catch {}
    }
    try { browser?.process()?.kill('SIGKILL') } catch {}
    process.exit(abortCode)
  }
  shuttingDown = true
  cleanup()
  void abort(code)
}
process.on('SIGINT', () => onSignal(130))
process.on('SIGTERM', () => onSignal(143))

// Wait for preview to be ready
try {
  await waitForPort(PREVIEW_HOST, PREVIEW_PORT, CONNECT_TIMEOUT_MS)
} catch (err) {
  console.error('[a11y] ERROR: Preview server did not start:', err.message)
  await abort(1)
}
console.log(`[a11y] Preview ready at http://${PREVIEW_HOST}:${PREVIEW_PORT}`)

// 221 D-02: identity assertion — the server on the port must be the one this sweep spawned,
// serving the variant this sweep asked for.
let identity = null
try {
  const resp = await fetch(`http://${PREVIEW_HOST}:${PREVIEW_PORT}/__a11y-variant`)
  identity = await resp.json()
} catch {
  identity = null
}
if (!identity || identity.variant !== VARIANT) {
  console.error(
    `[a11y] FAIL: preview server reports variant ${identity ? identity.variant : '(no sentinel response)'}, expected ${VARIANT} — not the server this sweep spawned (221 D-02)`,
  )
  await abort(1)
}
// 221 WR-05: the variant alone does not prove ownership (a leftover preview of the SAME variant
// would pass). The answering server's process must belong to the process group this sweep spawned
// (detached spawn => pgid === previewProc.pid).
let identityPgid = NaN
try {
  identityPgid = Number(execFileSync('ps', ['-o', 'pgid=', '-p', String(identity.pid)]).toString().trim())
} catch {}
if (!Number.isInteger(identityPgid) || identityPgid !== previewProc.pid) {
  console.error(
    `[a11y] FAIL: preview server pid ${identity.pid} is in process group ${Number.isNaN(identityPgid) ? '(unknown)' : identityPgid}, not this sweep's group ${previewProc.pid} — not the server this sweep spawned (221 WR-05)`,
  )
  await abort(1)
}
console.log(`[a11y] Preview identity confirmed: variant=${identity.variant} pid=${identity.pid} pgid=${identityPgid}`)

// --- Launch headless Chrome ---
// 221 WR-04: puppeteer's default handleSIGINT/SIGTERM/SIGHUP call process.exit() themselves and
// pre-empt abort(), skipping the preview teardown. The harness owns its signals.
const OWN_SIGNALS = { handleSIGINT: false, handleSIGTERM: false, handleSIGHUP: false }
try {
  browser = await puppeteer.launch({ channel: 'chrome', headless: true, args: ['--no-sandbox'], ...OWN_SIGNALS })
} catch {
  const execPath = process.env.PUPPETEER_EXECUTABLE_PATH
  if (!execPath) {
    console.error('[a11y] ERROR: System Chrome not found. Set PUPPETEER_EXECUTABLE_PATH to a Chrome binary.')
    await abort(1)
  }
  try {
    browser = await puppeteer.launch({ executablePath: execPath, headless: true, args: ['--no-sandbox'], ...OWN_SIGNALS })
  } catch (err) {
    console.error(`[a11y] ERROR: Chrome launch failed (${execPath}): ${err.message}`)
    await abort(1)
  }
}

const summary = []

// 221 D-06 / WR-03: ids of the honouring (empty AND loading), non-chrome handlers a page requested.
function honouringHits(urls) {
  return [...new Set(urls.map(u => matchHandler(u)).filter(Boolean)
    .filter(h => h.scope !== 'chrome' && (h.empty.body !== undefined || h.empty.emptyFrom) && h.loading.hold === true)
    .map(h => h.id))]
}

// 221 WR-04: any uncaught rejection inside the sweep (newPage, AxePuppeteer.analyze, ...) still
// reaches the full teardown below instead of only the synchronous single-SIGTERM `cleanup`.
try {
for (const { slug, path: routePath, contentMarker, interaction, variantMarkers, unmarkedEndpoints, variantInsensitive, insensitiveEndpoints, loadingSelector, loadingRetired } of ROUTES) {
  // 221-06 D-08 fallback: a route whose only data endpoint is also the auth/chrome probe cannot be
  // caught mid-load. Skipped LOUDLY (named exclusion row in UNMEASURED-EXCLUSIONS.md), never silently.
  if (VARIANT === 'loading' && loadingRetired) {
    console.log(`[a11y] NOTE [${slug}]: loading leg retired — ${loadingRetired}`)
    summary.push({ slug, violations: 0, console: 0, incomplete: 0, status: 'RETIRED' })
    continue
  }
  const url = `http://${PREVIEW_HOST}:${PREVIEW_PORT}${routePath}`
  console.log(`[a11y] Scanning ${slug} [${THEME}] (${url})...`)

  const page = await browser.newPage()
  // 216 D-01: seed the app's real theme-provider path by writing its localStorage key
  // BEFORE any page script runs — exercising `getStoredTheme`'s useState initializer exactly
  // as a real user visit would, rather than diverging from it. Rejected: forcing
  // `documentElement.classList` after load (diverges from the app path and races the
  // provider's effect); CDP `Emulation.setEmulatedMedia` (a silent no-op, because
  // `theme-provider.tsx` only consults `matchMedia` when `theme === 'system'`, which the
  // harness never sweeps). Registered once per page — this loop already opens a fresh page
  // per route, so hoisting this call out of the loop would leave two registrations firing on
  // the same page and silently reintroduce single-theme sweeping one layer down.
  await page.evaluateOnNewDocument(
    (key, value) => { localStorage.setItem(key, value) },
    THEME_STORAGE_KEY,
    THEME,
  )
  const consoleMsgs = []
  page.on('console', m => {
    if (m.type() === 'warn' || m.type() === 'error') consoleMsgs.push(m.text())
  })
  page.on('pageerror', e => consoleMsgs.push(String(e)))
  // 221 D-06: record every /api/ request so consumption is derived at run time.
  const apiRequests = []
  page.on('request', r => {
    try {
      const u = new URL(r.url())
      if (u.pathname.startsWith('/api/')) apiRequests.push(u.pathname + u.search)
    } catch {}
  })

  // 221 D-08: under `loading` the held request never settles, so networkidle2 would time out.
  // Navigate on 'load', then wait for the skeleton as positive proof of the loading state.
  const waitUntil = VARIANT === 'loading' ? 'load' : 'networkidle2'
  try {
    await page.goto(url, { waitUntil, timeout: 30_000 })
  } catch (err) {
    console.error(`[a11y] ERROR: Navigation to ${url} failed: ${err.message}`)
    exitCode = 1
    // Record the route so it appears in the summary table. Without this the
    // run still fails (exitCode is 1), but the route vanishes from the summary
    // and a maintainer has to scroll the raw log to find which one broke.
    summary.push({ slug, violations: 0, console: consoleMsgs.length, incomplete: 0, status: 'NAV_ERR' })
    await page.close()
    continue
  }

  // D-14 content-marker check — a route can declare an optional `contentMarker` CSS
  // selector in routes.json. This is checked here, AFTER navigation and BEFORE both the
  // axe scan and (in --update-baselines mode) any writeFileSync, so a route that renders
  // empty under the fixture harness fails loudly instead of producing a hollow baseline
  // or a hollow-but-passing diff. Restricted to the DEFAULT variant only (skipped for
  // VARIANT === 'empty'/'loading'): D-13's `empty` variant is intentionally empty and
  // `loading` intentionally shows a skeleton, so enforcing a content marker there would
  // contradict the fixture's own purpose — D-14 only asks that the DEFAULT variant render
  // real content. Uses a plain CSS selector via Puppeteer's standard `page.$()` support
  // (RESEARCH.md Assumption A3 flags `text=` pseudo-selector support as unconfirmed for
  // the pinned puppeteer-core 24.43.1 — a CSS selector is always available).
  if (contentMarker && VARIANT === 'default') {
    const found = await page.waitForSelector(contentMarker, { timeout: 5_000 }).catch(() => null)
    if (!found) {
      console.error(
        `[a11y] FAIL [${slug}]: content marker "${contentMarker}" not found — route rendered empty`,
      )
      exitCode = 1
      summary.push({ slug, violations: 0, console: consoleMsgs.length, incomplete: 0, status: 'FAIL' })
      await page.close()
      continue
    }
  }

  // 221 D-05: render-state guard. BEFORE the axe scan and any baseline write. Under default
  // every declared marker must be present; under empty/loading every one must be absent (and
  // under loading the skeleton must be present). A sweep that measured the wrong server or a
  // fixture that did not take effect fails here instead of baselining a hollow page.
  if (variantMarkers) {
    const present = {}
    let skeleton
    let emptyWitnesses
    if (VARIANT === 'loading') {
      skeleton = !!(await page.waitForSelector(loadingSelector ?? DEFAULT_LOADING_SELECTOR, { timeout: 5_000 }).catch(() => null))
    }
    // 221 WR-02: under `empty`, WAIT for the positive empty-state witness before the instantaneous
    // marker-absence probe below, so a page that has not rendered yet cannot pass by absence.
    // 221 WR-12: wait for EVERY required witness, not the first match. /hardware needs one from
    // each of three independently fetched panels, and networkidle2 tolerates two in-flight
    // requests, so reading witnesses when the first appears is a race in a required job.
    // A condition wait (bounded), never a sleep; a timeout fails loudly naming what was observed.
    // 221 WR-13: each witness is bound to its marked endpoint ([data-a11y-empty="<id>"]).
    if (VARIANT === 'empty') {
      const required = requiredEmptyWitnesses(variantMarkers)
      const sels = Object.values(required)
      const reached = await page
        .waitForFunction(ss => ss.every(s => document.querySelector(s) !== null), { timeout: EMPTY_WITNESS_WAIT_MS }, sels)
        .then(() => true, () => false)
      emptyWitnesses = {}
      for (const [id, sel] of Object.entries(required)) emptyWitnesses[id] = (await page.$$(sel)).length
      if (!reached) {
        const seen = Object.entries(emptyWitnesses).map(([id, n]) => `${id}=${n}`).join(', ')
        console.error(
          `[a11y] FAIL [${slug}]: waited ${EMPTY_WITNESS_WAIT_MS}ms for one empty-state witness per marked endpoint; observed ${seen} (221 WR-12/WR-13)`,
        )
      }
    }
    // 221 D-06: any honouring, non-chrome handler this page actually requested must be declared.
    const hitIds = honouringHits(apiRequests)
    const declared = new Set([...Object.keys(variantMarkers), ...Object.keys(unmarkedEndpoints ?? {})])
    const undeclared = hitIds.filter(id => !declared.has(id))
    for (const id of undeclared) {
      console.error(
        `[a11y] FAIL [${slug}]: page requested honouring endpoint '${id}' that routes.json does not declare — add a marker or an unmarkedEndpoints reason (221 D-06)`,
      )
    }
    if (undeclared.length > 0) {
      exitCode = 1
      summary.push({ slug, violations: 0, console: consoleMsgs.length, incomplete: 0, status: 'FAIL' })
      await page.close()
      continue
    }
    for (const selector of Object.values(variantMarkers)) {
      if (VARIANT === 'default') {
        present[selector] = !!(await page.waitForSelector(selector, { timeout: 5_000 }).catch(() => null))
      } else {
        present[selector] = !!(await page.$(selector))
      }
    }
    const rsViolations = renderStateViolations({
      variant: VARIANT,
      slug,
      markers: variantMarkers,
      present,
      skeleton,
      loadingSelector: loadingSelector ?? DEFAULT_LOADING_SELECTOR,
      emptyWitnesses,
    })
    if (rsViolations.length > 0) {
      for (const line of rsViolations) console.error(`[a11y] FAIL [${slug}]: ${line}`)
      exitCode = 1
      summary.push({ slug, violations: 0, console: consoleMsgs.length, incomplete: 0, status: 'FAIL' })
      await page.close()
      continue
    }
  } else if (variantInsensitive) {
    console.log(`[a11y] NOTE [${slug}]: variant-insensitive — ${variantInsensitive}`)
    // 221 WR-03: the opt-out is not self-attested. Every honouring, non-chrome endpoint the page
    // actually requested must be named in insensitiveEndpoints with its own reason (and its own
    // UNMEASURED-EXCLUSIONS row), mirroring unmarkedEndpoints on marked routes.
    const hit = honouringHits(apiRequests)
    console.log(`[a11y] NOTE [${slug}]: honouring endpoints hit: ${hit.join(', ') || '(none)'}`)
    const undeclaredInsensitive = hit.filter(id => !Object.hasOwn(insensitiveEndpoints ?? {}, id))
    for (const id of undeclaredInsensitive) {
      console.error(
        `[a11y] FAIL [${slug}]: variant-insensitive route requested honouring endpoint '${id}' that insensitiveEndpoints does not declare — mark the route, or give '${id}' its own reason and exclusion row (221 WR-03)`,
      )
    }
    if (undeclaredInsensitive.length > 0) {
      exitCode = 1
      summary.push({ slug, violations: 0, console: consoleMsgs.length, incomplete: 0, status: 'FAIL' })
      await page.close()
      continue
    }
  }

  // Run axe with WCAG 2A/2AA tags
  await requireSettled(page, slug)
  const results = await new AxePuppeteer(page).withTags(['wcag2a', 'wcag2aa']).analyze()
  // RESEARCH Pitfall 3 / Assumption A2: axe's `incomplete` array holds rules it could not
  // resolve either way (e.g. a `color-contrast` check it cannot compute) — never gated on
  // this phase, but logged so a needs-manual-review result is visible rather than invisible.
  const incompleteCount = results.incomplete.length
  console.log(`[a11y] ${slug} [${THEME}]: violations=${results.violations.length} incomplete=${incompleteCount}`)

  let newViolationsCount = 0
  let routeStatus = 'PASS'

  const baselinePath = resolve(A11Y_DIR, baselineFilename(slug, VARIANT, THEME))

  if (UPDATE_BASELINES) {
    // Write baseline snapshot: per-(route, rule) count budget (D-01), no selectors stored
    // (D-02), justifications carried forward from the previous file (165-CONTEXT.md D-06,
    // and — for the merge-not-rewrite property this carry-forward implements — Phase 185 D-05).
    const previous = existsSync(baselinePath)
      ? JSON.parse(readFileSync(baselinePath, 'utf8'))
      : null
    const previousEntries = previous?.entries ?? []

    const { entries, refusedCritical } = buildBaselineEntries(slug, results.violations, {
      previousEntries,
    })

    const baseline = {
      route: slug,
      generated: new Date().toISOString(),
      entries,
    }
    writeFileSync(baselinePath, JSON.stringify(baseline, null, 2) + '\n')
    console.log(`[a11y] Wrote baseline for ${slug}: ${entries.length} rule(s)`)

    if (refusedCritical.length > 0) {
      exitCode = 1
      routeStatus = 'FAIL'
      for (const entry of refusedCritical) {
        console.error(
          `[a11y] REFUSED [${slug}]: ${entry.rule} is impact:critical and cannot be baselined — fix it in the UI`,
        )
      }
    }
  } else {
    // Diff mode: compare live per-(route, rule) counts against the saved baseline (D-01/D-13),
    // refusing any critical-impact violation regardless of baseline state (D-14) and failing
    // on any missing/placeholder justification (D-06).
    //
    // A missing baseline file is a deliberate hard error, not a silent empty-violations
    // fallback (D-15) — that fallback was the actual defect that made the empty-state CI gate
    // a no-op: it made every route unconditionally pass regardless of live violations.
    if (!existsSync(baselinePath)) {
      // 216 D-15: the remediation command names the theme too, not just the variant — a
      // missing light baseline must point at `a11y:baseline:light`, never the dark command.
      const generateCmd =
        THEME === 'light'
          ? 'npm run a11y:baseline:light'
          : VARIANT === 'default'
            ? 'npm run a11y:baseline'
            : `npm run a11y:baseline:${VARIANT}`
      console.error(
        `[a11y] FAIL [${slug}]: missing baseline file ${baselinePath} — run \`${generateCmd}\` to generate it`,
      )
      exitCode = 1
      routeStatus = 'FAIL'
      summary.push({ slug, violations: 0, console: 0, incomplete: 0, status: routeStatus })
      await page.close()
      continue
    }

    const baseline = JSON.parse(readFileSync(baselinePath, 'utf8'))

    const { regressions, staleEntries, criticalViolations, missingJustifications } =
      compareToBaseline(slug, results.violations, baseline.entries ?? [])

    newViolationsCount = regressions.length

    for (const r of regressions) {
      exitCode = 1
      routeStatus = 'FAIL'
      console.error(
        `[a11y] FAIL [${slug}]: ${r.rule} count ${r.observedCount} exceeds baseline ${r.baselineCount}`,
      )
      if (r.samples[0]) {
        console.error(`    sample: ${r.samples[0]}`)
      }
    }

    for (const s of staleEntries) {
      exitCode = 1
      routeStatus = 'FAIL'
      console.error(
        `[a11y] FAIL [${slug}]: ${s.rule} count ${s.observedCount} is BELOW baseline ${s.baselineCount} — Baseline is stale — run npm run a11y:baseline to tighten`,
      )
    }

    for (const c of criticalViolations) {
      exitCode = 1
      routeStatus = 'FAIL'
      console.error(`[a11y] FAIL [${slug}]: ${c.rule} is impact:critical — never baselineable`)
    }

    for (const m of missingJustifications) {
      exitCode = 1
      routeStatus = 'FAIL'
      console.error(`[a11y] FAIL [${slug}]: ${m.rule} has no written justification`)
    }

    if (
      regressions.length === 0 &&
      staleEntries.length === 0 &&
      criticalViolations.length === 0 &&
      missingJustifications.length === 0
    ) {
      console.log(`[a11y] PASS [${slug}]: no regressions (${results.violations.length} live)`)
    }
  }

  // Phase 202-07 — optional per-route interaction step (F10a/F10b/F10c). Declared via
  // routes.json's `interaction: { slug, trigger, awaitSelector }` on the EXISTING route
  // entry — never a routes.json ROUTE entry of its own, so the base route above is always
  // scanned with the drawer closed and this is the only place the opened state is
  // captured. Runs AFTER the primary route's axe scan/baseline handling and BEFORE the
  // console-allowlist check below, so `consoleMsgs` (collected by the page-lifetime
  // listener registered above) picks up any console output the interaction itself
  // produces — F8 is specifically about that post-open console state.
  if (interaction) {
    const { slug: interactionSlug, trigger, awaitSelector } = interaction

    if (VARIANT !== 'default') {
      // F10c: the `empty` variant renders EmptyStateCard and `loading` renders
      // FindingsSkeleton — neither has table rows, so there is no trigger and no drawer
      // to open. This skip is a LOGGED line, never a silent continue: a silent failure to
      // find the selector would be indistinguishable from the trigger being broken.
      console.log(
        `[a11y] SKIP [${interactionSlug}] (route: ${slug}, variant: ${VARIANT}): interaction skipped by design — no table rows in this variant`,
      )
    } else {
      const triggerHandle = await page.waitForSelector(trigger, { timeout: 5_000 }).catch(() => null)
      if (!triggerHandle) {
        console.error(`[a11y] FAIL [${interactionSlug}]: trigger "${trigger}" not found`)
        exitCode = 1
        summary.push({ slug: interactionSlug, violations: 0, console: 0, incomplete: 0, status: 'FAIL' })
      } else {
        await triggerHandle.click()
        const opened = await page.waitForSelector(awaitSelector, { timeout: 5_000 }).catch(() => null)
        if (!opened) {
          console.error(
            `[a11y] FAIL [${interactionSlug}]: awaitSelector "${awaitSelector}" never appeared after clicking trigger — drawer did not open`,
          )
          exitCode = 1
          summary.push({ slug: interactionSlug, violations: 0, console: 0, incomplete: 0, status: 'FAIL' })
        } else {
          // Second, independent axe scan of the opened state — reuses the exact same
          // helpers the primary route scan above uses (buildBaselineEntries /
          // compareToBaseline / baselineFilename); no parallel baseline code path.
          await requireSettled(page, interactionSlug)
          const interactionResults = await new AxePuppeteer(page).withTags(['wcag2a', 'wcag2aa']).analyze()
          const interactionIncompleteCount = interactionResults.incomplete.length
          console.log(`[a11y] ${interactionSlug} [${THEME}]: violations=${interactionResults.violations.length} incomplete=${interactionIncompleteCount}`)

          let interactionViolationsCount = 0
          let interactionStatus = 'PASS'
          const interactionBaselinePath = resolve(A11Y_DIR, baselineFilename(interactionSlug, VARIANT, THEME))

          if (UPDATE_BASELINES) {
            const previous = existsSync(interactionBaselinePath)
              ? JSON.parse(readFileSync(interactionBaselinePath, 'utf8'))
              : null
            const previousEntries = previous?.entries ?? []

            const { entries, refusedCritical } = buildBaselineEntries(
              interactionSlug,
              interactionResults.violations,
              { previousEntries },
            )

            const baseline = {
              route: interactionSlug,
              generated: new Date().toISOString(),
              entries,
            }
            writeFileSync(interactionBaselinePath, JSON.stringify(baseline, null, 2) + '\n')
            console.log(`[a11y] Wrote baseline for ${interactionSlug}: ${entries.length} rule(s)`)

            if (refusedCritical.length > 0) {
              exitCode = 1
              interactionStatus = 'FAIL'
              for (const entry of refusedCritical) {
                console.error(
                  `[a11y] REFUSED [${interactionSlug}]: ${entry.rule} is impact:critical and cannot be baselined — fix it in the UI`,
                )
              }
            }
          } else {
            if (!existsSync(interactionBaselinePath)) {
              const generateCmd =
                THEME === 'light'
                  ? 'npm run a11y:baseline:light'
                  : VARIANT === 'default'
                    ? 'npm run a11y:baseline'
                    : `npm run a11y:baseline:${VARIANT}`
              console.error(
                `[a11y] FAIL [${interactionSlug}]: missing baseline file ${interactionBaselinePath} — run \`${generateCmd}\` to generate it`,
              )
              exitCode = 1
              interactionStatus = 'FAIL'
            } else {
              const baseline = JSON.parse(readFileSync(interactionBaselinePath, 'utf8'))
              const { regressions, staleEntries, criticalViolations, missingJustifications } =
                compareToBaseline(interactionSlug, interactionResults.violations, baseline.entries ?? [])

              interactionViolationsCount = regressions.length

              for (const r of regressions) {
                exitCode = 1
                interactionStatus = 'FAIL'
                console.error(
                  `[a11y] FAIL [${interactionSlug}]: ${r.rule} count ${r.observedCount} exceeds baseline ${r.baselineCount}`,
                )
                if (r.samples[0]) {
                  console.error(`    sample: ${r.samples[0]}`)
                }
              }

              for (const s of staleEntries) {
                exitCode = 1
                interactionStatus = 'FAIL'
                console.error(
                  `[a11y] FAIL [${interactionSlug}]: ${s.rule} count ${s.observedCount} is BELOW baseline ${s.baselineCount} — Baseline is stale — run npm run a11y:baseline to tighten`,
                )
              }

              for (const c of criticalViolations) {
                exitCode = 1
                interactionStatus = 'FAIL'
                console.error(`[a11y] FAIL [${interactionSlug}]: ${c.rule} is impact:critical — never baselineable`)
              }

              for (const m of missingJustifications) {
                exitCode = 1
                interactionStatus = 'FAIL'
                console.error(`[a11y] FAIL [${interactionSlug}]: ${m.rule} has no written justification`)
              }

              if (
                regressions.length === 0 &&
                staleEntries.length === 0 &&
                criticalViolations.length === 0 &&
                missingJustifications.length === 0
              ) {
                console.log(
                  `[a11y] PASS [${interactionSlug}]: no regressions (${interactionResults.violations.length} live)`,
                )
              }
            }
          }

          if (UPDATE_BASELINES && interactionStatus !== 'FAIL') {
            interactionStatus = 'WRITTEN'
          }

          summary.push({
            slug: interactionSlug,
            violations: interactionViolationsCount,
            console: 0,
            incomplete: interactionIncompleteCount,
            status: interactionStatus,
          })
        }
      }
    }
  }

  // Console allowlist check
  const unallowlisted = consoleMsgs.filter(msg => !ALLOWLIST_REGEXES.some(re => re.test(msg)))
  if (unallowlisted.length > 0) {
    exitCode = 1
    console.error(`[a11y] FAIL [${slug}]: ${unallowlisted.length} unallowlisted console message(s)`)
    for (const msg of unallowlisted) {
      console.error(`  - ${msg}`)
    }
  }
  if (unallowlisted.length > 0) {
    routeStatus = 'FAIL'
  }

  if (UPDATE_BASELINES && routeStatus !== 'FAIL') {
    routeStatus = 'WRITTEN'
  }

  summary.push({ slug, violations: newViolationsCount, console: unallowlisted.length, incomplete: incompleteCount, status: routeStatus })
  await page.close()
}

// 269 D-20 / D-22 (A11Y-06, DASH-16), A-03 / A-07: layout block. Default fixture variant only and
// never under --update-baselines (the Linux baseline regeneration job must not be failed by it).
// A FRESH page (never a sweep page, whose recording request listener is route-scoped) with exactly
// one interception handler serves a two-session /api/scans (so ScanSelector renders in the sidebar
// footer) and a targets_unreachable partial failure, both built in memory: fixture-scans.json and
// fixture-scan.json are not edited (fixture-coverage.test.ts requires one session in the file).
if (VARIANT === 'default' && !UPDATE_BASELINES) {
  // Review IN-10: declared outside the try so the finally closes it even when the block throws
  // (otherwise it stays open, with interception on, until browser teardown).
  let lpage = null
  try {
    const NAV_SEL = 'nav[aria-label="Dashboard navigation"]'
    const baseScans = JSON.parse(readFileSync(resolve(A11Y_DIR, 'fixture-scans.json'), 'utf8'))
    const baseScan = JSON.parse(readFileSync(resolve(A11Y_DIR, 'fixture-scan.json'), 'utf8'))
    const scansBody = [
      ...baseScans,
      { ...baseScans[0], scan_id: 'a11y-scan-0000', scanned_at: '2026-09-29T14:20:00Z' },
    ]
    const scanBody = {
      ...baseScan,
      partial_failures: [
        {
          stage: 'discovery',
          scanner: 'tls',
          error_category: 'targets_unreachable',
          error_message: 'Could not reach any of the 42 configured targets within the connection timeout; check routing, firewalls and the target list before re-running this stage of the scan',
        },
      ],
    }
    lpage = await browser.newPage()
    await lpage.evaluateOnNewDocument((key, value) => { localStorage.setItem(key, value) }, THEME_STORAGE_KEY, THEME)
    await lpage.setViewport({ width: 1440, height: 877 })
    const layoutConsole = []
    lpage.on('console', m => { if (m.type() === 'warn' || m.type() === 'error') layoutConsole.push(m.text()) })
    lpage.on('pageerror', e => layoutConsole.push(String(e)))
    await lpage.setRequestInterception(true)
    lpage.on('request', req => {
      let pathname = ''
      try { pathname = new URL(req.url()).pathname } catch {}
      if (pathname === '/api/scans') {
        req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(scansBody) })
      } else if (pathname === '/api/scan/latest') {
        req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(scanBody) })
      } else {
        req.continue()
      }
    })
    const origin = `http://${PREVIEW_HOST}:${PREVIEW_PORT}`
    const loadAt = async path => {
      await lpage.goto(`${origin}${path}`, { waitUntil: 'networkidle0' })
      await lpage.waitForSelector(NAV_SEL, { timeout: 10_000 })
    }
    const loadHome = () => loadAt('/')
    // Review IN-06: console messages are checked after every navigation, not once before the
    // link loop. Each call examines only the messages that arrived since the previous call.
    let consoleCursor = 0
    let layoutConsoleCount = 0
    const checkConsole = where => {
      const fresh = layoutConsole.slice(consoleCursor)
      consoleCursor = layoutConsole.length
      const unallowlisted = fresh.filter(msg => !ALLOWLIST_REGEXES.some(re => re.test(msg)))
      if (unallowlisted.length > 0) {
        exitCode = 1
        layoutConsoleCount += unallowlisted.length
        console.error(`[a11y] FAIL [layout-console]: ${unallowlisted.length} unallowlisted console message(s) ${where}`)
        for (const msg of unallowlisted) console.error(`  - ${msg}`)
      }
      return unallowlisted.length
    }
    await loadHome()
    const selectorPresent = await lpage.waitForSelector('[aria-label="Select scan"]', { timeout: 10_000 }).catch(() => null)
    if (!selectorPresent) {
      console.error('[a11y] FAIL [layout-sidebar-877]: ScanSelector did not render with two sessions; the reachability probe must not run without it')
      exitCode = 1
      summary.push({ slug: 'layout-sidebar-877', violations: 0, console: 0, incomplete: 0, status: 'FAIL' })
    } else {
      // D-22: Scanner Status category text measured against its cell and the detail cell.
      await lpage.waitForFunction(() => document.body.innerText.includes('Scanner Status'), { timeout: 10_000 }).catch(() => {})
      const measure = await lpage.evaluate(() => {
        const heading = [...document.querySelectorAll('*')].find(
          el => el.children.length === 0 && el.textContent.trim() === 'Scanner Status',
        )
        const card = heading?.closest('[class*="border"]') ?? heading?.parentElement?.parentElement
        const row = card?.querySelector('div.border-b')
        const spans = row ? [...row.children].filter(c => c.tagName === 'SPAN') : []
        const cell = spans.find(c => c.classList.contains('w-28'))
        const detail = spans[spans.length - 1]
        if (!cell || !detail || cell === detail) return null
        const range = document.createRange()
        range.selectNodeContents(cell)
        const rects = [...range.getClientRects()]
        return {
          textRight: rects.length ? Math.max(...rects.map(r => r.right)) : null,
          cellScrollWidth: cell.scrollWidth,
          cellClientWidth: cell.clientWidth,
          neighbourLeft: detail.getBoundingClientRect().left,
        }
      })
      console.log(`[a11y] layout [scanner-status-1440] measure: ${JSON.stringify(measure)}`)
      const statusViolations = judgeNoTextOverflow(measure ?? {})
      const statusConsole = checkConsole('on the first load (scanner-status measure)')
      for (const v of statusViolations) {
        exitCode = 1
        console.error(`[a11y] FAIL [layout-scanner-status-1440]: ${v}`)
      }
      summary.push({
        slug: 'layout-scanner-status-1440', violations: statusViolations.length, console: statusConsole,
        incomplete: 0, status: statusViolations.length || statusConsole ? 'FAIL' : 'PASS',
      })
      if (statusViolations.length === 0) console.log('[a11y] PASS [layout-scanner-status-1440]: category text inside its cell')

      // D-20, review WR-04: ONE per-link routine, shared by the real probe and both negative
      // controls, so each control exercises the live measurement code rather than a copy. A link
      // is brought into view the way a user does it, with the mouse wheel over the nav, never with
      // scrollIntoView: that also scrolls overflow:hidden containers, so a nav a mouse or trackpad
      // user cannot scroll still passed hit=true navigated=true. `prepare` runs after every load.
      const measureNav = () => lpage.evaluate(sel => {
        const nav = document.querySelector(sel)
        if (!nav) return null
        return { scrollHeight: nav.scrollHeight, clientHeight: nav.clientHeight, overflowY: getComputedStyle(nav).overflowY }
      }, NAV_SEL)
      const wheelIntoView = async idx => {
        for (let step = 0; step < 40; step++) {
          const pos = await lpage.evaluate((sel, i) => {
            const nav = document.querySelector(sel)
            const a = nav?.querySelectorAll('a')[i]
            if (!nav || !a) return null
            const nr = nav.getBoundingClientRect()
            const r = a.getBoundingClientRect()
            return {
              inView: r.top >= nr.top && r.bottom <= nr.bottom,
              below: r.bottom > nr.bottom,
              x: nr.left + nr.width / 2,
              y: nr.top + Math.min(nr.height / 2, 40),
              scrollTop: nav.scrollTop,
            }
          }, NAV_SEL, idx)
          if (!pos || pos.inView) return
          await lpage.mouse.move(pos.x, pos.y)
          await lpage.mouse.wheel({ deltaY: pos.below ? 120 : -120 })
          await new Promise(r => setTimeout(r, 150))
          const after = await lpage.evaluate(sel => document.querySelector(sel)?.scrollTop ?? 0, NAV_SEL)
          if (after === pos.scrollTop) return // the wheel cannot scroll this nav: leave the link where it is
        }
      }
      // Review IN-06: the probe starts on a route that is not the link's own, so `navigated` can
      // only pass because of the click (the `/` link used to pass while still sitting on `/`).
      const probeLink = async (idx, prepare, linkPaths) => {
        const target = linkPaths[idx]
        const startPath = target === '/' ? (linkPaths.find(p => p && p !== '/') ?? '/') : '/'
        await loadAt(startPath)
        if (prepare) await prepare()
        await wheelIntoView(idx)
        const info = await lpage.evaluate((sel, i) => {
          const a = document.querySelectorAll(`${sel} a`)[i]
          if (!a) return null
          const r = a.getBoundingClientRect()
          const x = r.left + r.width / 2
          const y = r.top + r.height / 2
          const el = document.elementFromPoint(x, y)
          return {
            label: (a.getAttribute('aria-label') || a.textContent || '').trim() || a.getAttribute('href'),
            pathname: new URL(a.href, location.href).pathname,
            x, y, hitIsLink: !!el && (el === a || a.contains(el)),
          }
        }, NAV_SEL, idx)
        if (!info) return { label: `link #${idx}`, pathname: target, startPath, hitIsLink: false, navigated: false }
        const base = { label: info.label, pathname: info.pathname, startPath }
        // A covered or off-screen centre is not clicked: the click would land on whatever covers it.
        if (!info.hitIsLink) return { ...base, hitIsLink: false, navigated: false }
        await lpage.mouse.click(info.x, info.y)
        const navigated = await lpage
          .waitForFunction(p => location.pathname === p, { timeout: 5_000 }, info.pathname)
          .then(() => true, () => false)
        // Settle the destination page before reading its console messages.
        await lpage.waitForNetworkIdle({ idleTime: 200, timeout: 5_000 }).catch(() => {})
        return { ...base, hitIsLink: info.hitIsLink, navigated }
      }
      // Runs the whole probe. `stopOnViolation` lets a control stop at its first red link.
      const runNavProbe = async ({ prepare, stopOnViolation = false, log = null } = {}) => {
        await loadHome()
        if (prepare) await prepare()
        const navMeasure = await measureNav()
        const linkPaths = await lpage.evaluate(
          sel => [...document.querySelectorAll(`${sel} a`)].map(a => new URL(a.href, location.href).pathname),
          NAV_SEL,
        )
        const results = []
        for (let i = 0; i < linkPaths.length; i++) {
          const r = await probeLink(i, prepare, linkPaths)
          results.push(r)
          if (log) log(r)
          checkConsole(`after navigating to ${r.label} (${r.pathname ?? '?'})`)
          if (stopOnViolation && judgeNavReachability([r]).length) break
        }
        return {
          navMeasure,
          results,
          scrollViolations: judgeNavScrollable(navMeasure),
          linkViolations: judgeNavReachability(results),
        }
      }

      const real = await runNavProbe({
        log: r => console.log(`[a11y] layout [sidebar-877] ${r.label}: from=${r.startPath} hit=${r.hitIsLink} navigated=${r.navigated}`),
      })
      console.log(`[a11y] layout [sidebar-877] nav measure: ${JSON.stringify(real.navMeasure)}`)
      const navViolations = [...real.scrollViolations, ...real.linkViolations]
      for (const v of navViolations) {
        exitCode = 1
        console.error(`[a11y] FAIL [layout-sidebar-877]: ${v}`)
      }
      summary.push({
        slug: 'layout-sidebar-877', violations: navViolations.length, console: layoutConsoleCount - statusConsole, incomplete: 0,
        status: navViolations.length || layoutConsoleCount > statusConsole ? 'FAIL' : 'PASS',
      })
      if (navViolations.length === 0) console.log(`[a11y] PASS [layout-sidebar-877]: ${real.results.length} links reachable`)

      // Negative controls (A-03, review WR-04), both through runNavProbe above. Their expected
      // failure is consumed only by the detected / NOT-detected check: no exitCode, no FAIL line,
      // no summary row unless a control is NOT detected.
      //  1. A-03's control: the nav set to overflow-y: hidden. Detected only if BOTH the
      //     scrollability judge and the wheel-driven per-link probe go red, which proves the
      //     scrollIntoView masking is gone. If the nav does not overflow at 1440x877, the control
      //     runs at a shorter viewport so it always has links below the fold.
      //  2. An opaque overlay over the lower half of the nav: hit-testing alone must go red.
      const reportControl = (name, detected, detail) => {
        if (detected) {
          console.log(`[a11y] layout negative control [${name}]: detected (${detail})`)
        } else {
          console.error(`[a11y] layout negative control [${name}]: NOT detected: ${detail}`)
          exitCode = 1
          summary.push({ slug: `layout-negative-control-${name}`, violations: 0, console: 0, incomplete: 0, status: 'FAIL' })
        }
      }
      const hideOverflow = () => lpage.evaluate(sel => { document.querySelector(sel).style.overflowY = 'hidden' }, NAV_SEL)
      const realOverflows = real.navMeasure && real.navMeasure.scrollHeight > real.navMeasure.clientHeight
      if (!realOverflows) await lpage.setViewport({ width: 1440, height: 560 })
      const hidden = await runNavProbe({ prepare: hideOverflow, stopOnViolation: true })
      if (!realOverflows) await lpage.setViewport({ width: 1440, height: 877 })
      const hiddenRed = hidden.results.find(r => !r.hitIsLink)
      reportControl(
        'overflow-hidden',
        hidden.scrollViolations.length > 0 && !!hiddenRed,
        `viewport ${realOverflows ? '1440x877' : '1440x560'}, scroll judge ${hidden.scrollViolations.length ? 'red' : 'green'}, `
          + `first unreachable link ${hiddenRed ? hiddenRed.label : 'none'}`,
      )
      const addOverlay = () => lpage.evaluate(sel => {
        const nr = document.querySelector(sel).getBoundingClientRect()
        const ov = document.createElement('div')
        ov.id = 'a11y-negative-control-overlay'
        ov.style.cssText = `position:fixed;left:${nr.left}px;width:${nr.width}px;top:${nr.top + nr.height / 2}px;height:${nr.height / 2}px;background:#000;z-index:2147483647;pointer-events:auto`
        document.body.appendChild(ov)
      }, NAV_SEL)
      const overlay = await runNavProbe({ prepare: addOverlay, stopOnViolation: true })
      const overlayRed = overlay.results.find(r => !r.hitIsLink)
      reportControl('overlay', !!overlayRed, `first covered link ${overlayRed ? overlayRed.label : 'none'}`)
      // The controls navigate too; a console message raised there is a real failure, not part
      // of a control's expected red.
      checkConsole('during the negative controls')
    }
  } catch (err) {
    console.error(`[a11y] FAIL [layout]: layout block aborted: ${err?.stack ?? err}`)
    exitCode = 1
  } finally {
    if (lpage) await lpage.close().catch(() => {})
  }
}
} catch (err) {
  // 221 WR-10: a signal that closes the browser (or a terminal/CI group SIGINT that kills Chrome
  // directly) rejects the in-flight page call, and that rejection can be dispatched before the
  // signal handler. Give a pending signal a moment to land, then yield to it: an interrupted run
  // is reported as interrupted, never as an "uncaught error" with exit 1.
  if (abortCode === null) await new Promise(r => setTimeout(r, 250))
  if (abortCode !== null) {
    console.error(`[a11y] sweep interrupted (exit ${abortCode}); in-flight page call ended: ${err?.message ?? err}`)
  } else {
    console.error(`[a11y] FAIL: sweep aborted by an uncaught error: ${err?.stack ?? err}`)
    exitCode = 1
  }
} finally {
  await teardown()
}
// 221 WR-10: a signal that arrived during the sweep or its teardown owns the exit status.
if (abortCode !== null) process.exit(abortCode)

// 216 D-17: in-process ledger collection is gone. Theme is now a per-process dimension
// (D-01/D-02), so a single `--update-baselines` invocation can only ever see ONE theme — it
// was structurally incapable of producing a theme-complete ACCEPTED-VIOLATIONS.md, and left
// alone would silently narrow the ledger to whichever theme's process ran last. Regeneration
// now reads every committed baseline file from disk across every theme
// (`tests/a11y/ledger-input.mjs`), so it cannot be partial by construction. Run the dedicated
// command afterward instead of writing here.
if (UPDATE_BASELINES) {
  console.log(
    '[a11y] Baselines written. Run `npm run a11y:ledger` to regenerate ACCEPTED-VIOLATIONS.md across all themes.',
  )
}

console.log('\n[a11y] Summary:')
for (const { slug, violations, console: consoleCount, incomplete, status } of summary) {
  console.log(`  ${status.padEnd(7)} ${slug} — violations: ${violations}, console: ${consoleCount}, incomplete: ${incomplete ?? 0}`)
}

process.exit(exitCode)
