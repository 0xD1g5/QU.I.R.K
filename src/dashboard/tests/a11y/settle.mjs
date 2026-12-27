// 261016-a11y-storyline-contrast-flake: axe must not sample colours mid-transition. Clicking the
// Storyline trigger hovers it, then the drawer's overlay takes the pointer away, so the button
// fades from --accent back to transparent over 150ms. On a slow runner the scan landed inside that
// fade and measured contrast as low as 1.18; both end states pass.
export const SETTLE_TIMEOUT_MS = 5_000
export const SETTLE_CLEAN_FRAMES = 3

/**
 * Animations that will end by themselves. Infinite ones (the skeleton pulse) never do, so waiting
 * on them would hang every loading scan. Self-contained: it is also serialised into the page.
 * @param {{getAnimations: () => any[]}} doc
 */
export function runningFiniteAnimations(doc) {
  return doc.getAnimations().filter(a => {
    if (a.playState === 'finished' || a.playState === 'idle' || a.playState === 'paused') return false
    const end = a.effect?.getComputedTiming?.().endTime
    return Number.isFinite(Number(end))
  })
}

/**
 * Resolves true once no finite animation has run for SETTLE_CLEAN_FRAMES consecutive frames (the
 * hover-out fade starts a frame or two after the overlay mounts), false on timeout.
 * @param {{waitForFunction: Function}} page
 */
export async function waitForAnimationsSettled(page, timeout = SETTLE_TIMEOUT_MS) {
  try {
    await page.waitForFunction(
      (src, need) => {
        const running = new Function(`return (${src})`)()(document)
        window.__a11yCleanFrames = running.length === 0 ? (window.__a11yCleanFrames ?? 0) + 1 : 0
        if (window.__a11yCleanFrames < need) return false
        window.__a11yCleanFrames = 0
        return true
      },
      { polling: 'raf', timeout },
      runningFiniteAnimations.toString(),
      SETTLE_CLEAN_FRAMES,
    )
    return true
  } catch {
    return false
  }
}
