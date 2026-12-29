/**
 * Phase 279 plan 09 (D-14, D-24, D-25): every label this phase shows reads at 4.5:1 or more, at
 * rest and on hover, in both themes, and the /print chips do too.
 *
 * Everything is read from the source files at run time: the style maps of identity.tsx,
 * findings.tsx and motion.tsx, the inline label classes of those pages, the variant strings of
 * ui/badge.tsx and PRINT_CSS of print.tsx. Tokens come from index.css. Each harvest has a minimum
 * count, so an empty match cannot pass. No colour class is written in this file (the Tailwind JIT
 * guard rejects an intact arbitrary-value class in a test): only regular expressions.
 *
 * The page rules are not asserted by the sweep for hover and not at all for /print, so this is
 * where they are measured.
 */
import { describe, it, expect } from "vitest"
import { readFileSync } from "node:fs"
import path from "node:path"
import { contrastRatio, themeBlocks, resolveToken, blendOver } from "./color-contrast-helpers"

const SRC = path.resolve(__dirname, "../..")
const read = (rel: string) => readFileSync(path.join(SRC, rel), "utf8")
const css = read("index.css")
const { dark, light } = themeBlocks(css)
const THEMES = [["dark", dark], ["light", light]] as const
const AA = 4.5

const BG_RE = /bg-\[hsl\(var\(--([\w-]+)\)\)\]/
const FG_TOKEN_RE = /text-\[hsl\(var\(--([\w-]+)\)\)\]/
// a double-quoted string holding one background class and one text colour
const LABEL_STRING_RE = /"([^"\n]*bg-\[hsl\(var\(--[\w-]+\)\)\][^"\n]*)"/g

function fgHex(classes: string, block: string): string {
  if (/\btext-white\b/.test(classes)) return "#ffffff"
  const m = classes.match(FG_TOKEN_RE)
  if (!m) throw new Error(`no text colour in "${classes}"`)
  const hex = resolveToken(m[1], block, dark)
  if (!hex) throw new Error(`--${m[1]} unresolvable`)
  return hex
}

function harvest(): { file: string; classes: string }[] {
  const out: { file: string; classes: string }[] = []
  for (const file of ["pages/identity.tsx", "pages/findings.tsx", "pages/motion.tsx"]) {
    const src = read(file)
    for (const m of src.matchAll(LABEL_STRING_RE)) {
      if (/\btext-white\b|text-\[hsl/.test(m[1])) out.push({ file, classes: m[1] })
    }
  }
  return out
}

/** Hover background the Badge base would put under a label: the variant's `hover:bg-X/NN`. */
function variantHovers(): { variant: string; token: string; alpha: number }[] {
  const src = read("components/ui/badge.tsx")
  const out: { variant: string; token: string; alpha: number }[] = []
  for (const m of src.matchAll(/(\w+):\s*\n?\s*"([^"]*)"/g)) {
    const h = m[2].match(/hover:bg-([\w-]+)\/(\d+)/)
    if (h) out.push({ variant: m[1], token: h[1], alpha: Number(h[2]) / 100 })
  }
  return out
}

const PAIRS = harvest()

describe("Phase 279 label contrast, from the source files (D-14)", () => {
  it("harvests the labels of the three pages, so an empty match cannot pass", () => {
    expect(PAIRS.length).toBeGreaterThanOrEqual(20)
    for (const f of ["identity.tsx", "findings.tsx", "motion.tsx"]) {
      expect(PAIRS.filter((p) => p.file.endsWith(f)).length, f).toBeGreaterThanOrEqual(5)
    }
  })

  it("every label pair is at least 4.5:1 at rest, dark and light", () => {
    const bad: string[] = []
    for (const [theme, block] of THEMES) {
      for (const p of PAIRS) {
        const bg = resolveToken(p.classes.match(BG_RE)![1], block, dark)!
        const r = contrastRatio(fgHex(p.classes, block), bg)
        if (r < AA) bad.push(`${theme} ${p.file}: ${p.classes} = ${r.toFixed(2)}`)
      }
    }
    expect(bad).toEqual([])
  })

  it("hovering a badge does not change its colour: no variant carries a hover background (U-01)", () => {
    expect(variantHovers()).toEqual([])
  })

  it("every label pair is at least 4.5:1 on hover, dark and light (the hover background of the variant, if any, over the card)", () => {
    const hovers = variantHovers()
    const bad: string[] = []
    for (const [theme, block] of THEMES) {
      const card = resolveToken("card", block, dark)!
      for (const p of PAIRS) {
        let bg = resolveToken(p.classes.match(BG_RE)![1], block, dark)!
        // a label's own background is what tailwind-merge keeps; a surviving variant hover class wins on hover
        for (const h of hovers) {
          const tok = resolveToken(h.token, block, dark)!
          bg = blendOver(`rgba(${[1, 3, 5].map((i) => parseInt(tok.slice(i, i + 2), 16)).join(",")},${h.alpha})`, card)
        }
        const r = contrastRatio(fgHex(p.classes, block), bg)
        if (r < AA) bad.push(`${theme} hover ${p.file}: ${p.classes} = ${r.toFixed(2)}`)
      }
    }
    expect(bad).toEqual([])
  })
})

describe("Phase 279 /print chips (D-24, D-25 U-08)", () => {
  const print = read("pages/print.tsx")
  const tokens: Record<string, string> = {}
  for (const m of css.matchAll(/--(print[-][\w-]+):\s*(#[0-9a-fA-F]{6})/g)) tokens[m[1]] = m[2]
  const RULE_RE = /"\.([\w-]+)\{background:var\(--(print[-][\w-]+)\);color:var\(--(print[-][\w-]+)\)\}"/g
  const rules = [...print.matchAll(RULE_RE)].map((m) => ({ cls: m[1], bg: tokens[m[2]], fg: tokens[m[3]] }))

  it("reads the chip rules of PRINT_CSS, so an empty match cannot pass", () => {
    expect(rules.length).toBeGreaterThanOrEqual(12)
    for (const c of ["sev-HIGH", "qs-Safe", "hw-tier-2"]) expect(rules.map((r) => r.cls)).toContain(c)
  })

  it("every chip is at least 4.5:1 on its paper colour", () => {
    const bad = rules.filter((r) => contrastRatio(r.fg, r.bg) < AA).map((r) => `${r.cls} ${contrastRatio(r.fg, r.bg).toFixed(2)}`)
    expect(bad).toEqual([])
  })

  it("the HIGH label is dark on orange and the Safe chip is dark on green", () => {
    const high = rules.find((r) => r.cls === "sev-HIGH")!
    const safe = rules.find((r) => r.cls === "qs-Safe")!
    expect(contrastRatio(high.fg, high.bg)).toBeGreaterThanOrEqual(7)
    expect(contrastRatio(safe.fg, safe.bg)).toBeGreaterThanOrEqual(9)
  })
})
