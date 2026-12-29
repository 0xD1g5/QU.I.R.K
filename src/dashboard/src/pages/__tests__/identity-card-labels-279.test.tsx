import { describe, it, expect, afterEach, vi } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"

// Phase 279 DASH-17 (D-01, D-02, D-03, D-17, D-25, D-31). One line per cell of the two combination
// tables of 279-UI-SPEC.md S1, each with the exact label, the exact colour pair, and the exact note
// or no note element. The expected values are written out here, not derived from the module under
// test, so a rule moved in identity-status.ts turns a line red.

vi.mock("@/hooks/useScanData", () => ({
  useScanData: () => scanDataReturn,
}))

let scanDataReturn: { data: unknown; loading: boolean; error: string | null }

afterEach(() => {
  cleanup()
})

// Colour pairs of the UI-SPEC "Label colour pairs" table. Each class is assembled at run time:
// an intact arbitrary-value class written in a __tests__ file is scanned by the Tailwind JIT
// (see components/__tests__/tailwind-jit-safety-guard.test.ts), so none is written out here.
const arb = (prefix: string, value: string) => `${prefix}-[${value}]`
const tok = (name: string) => `hsl(var(--${name}))`
const PAIR = {
  critical: [arb("bg", tok("status-critical")), "text-white"],
  high: [arb("bg", tok("risk-badge-high")), arb("text", tok("risk-badge-high-foreground"))],
  warning: [arb("bg", tok("status-warning")), arb("text", tok("status-warning-foreground"))],
  low: [arb("bg", tok("chart-tls")), arb("text", tok("chart-tls-foreground"))],
  neutral: [arb("bg", tok("status-neutral")), "text-white"],
} as const
type Pair = keyof typeof PAIR

const PHASE = "kerberos_scanning"
const NO_ANSWER_DETAIL = "2 of 2 targets did not answer: a.example (unreachable: timed out)"

type Situation =
  | "ok" // phase ran, nothing was left unfinished
  | "nc1" // phase ran, one check not completed
  | "nc3" // phase ran, three checks not completed
  | "noanswer" // phase skipped, reason failed, detail of the no-target-answered shape
  | "crashed" // phase skipped, reason failed, detail of a raised exception
  | "notrun" // phase skipped, reason missing-extra
  | "off" // phase disabled by config

function dataFor(severities: string[], situation: Situation, count?: number, phase?: Record<string, unknown> | null) {
  const phases: Record<Situation, Record<string, unknown> | null> = {
    ok: { status: "ran", reason: null, detail: "" },
    nc1: { status: "ran", reason: null, detail: "" },
    nc3: { status: "ran", reason: null, detail: "" },
    noanswer: { status: "skipped", reason: "failed", detail: NO_ANSWER_DETAIL },
    crashed: { status: "skipped", reason: "failed", detail: "RuntimeError" },
    notrun: { status: "skipped", reason: "missing-extra", detail: "kerberos extra missing" },
    off: { status: "skipped", reason: "disabled-by-config", detail: "kerberos_targets empty" },
  }
  const incomplete = count ?? (situation === "nc1" ? 1 : situation === "nc3" ? 3 : 0)
  const chosen = phase === undefined ? phases[situation] : phase
  return {
    identity_findings: severities.map((severity, i) => ({
      host: `dc${i}.example`, port: 88, severity, title: `finding ${i}`, protocol: "KERBEROS", algorithm: "rc4-hmac",
    })),
    identity_checks: incomplete > 0 ? [{ protocol: "KERBEROS", incomplete_count: incomplete }] : [],
    coverage: chosen === null
      ? { recorded: true, ran: 0, skipped: 0, phases: [] }
      : { recorded: true, ran: 0, skipped: 1, phases: [{ phase_name: PHASE, label: "Kerberos", duration_sec: null, ...chosen }] },
  }
}

async function renderCard(data: unknown) {
  scanDataReturn = { data, loading: false, error: null }
  const { IdentityPage } = await import("@/pages/identity")
  render(<IdentityPage />)
  const heading = screen.getByText("Kerberos")
  const card = heading.closest('[class*="rounded-xl"]') as HTMLElement
  expect(card).not.toBeNull()
  return card
}

/** The card's label chip, count line and note element. */
function readCard(card: HTMLElement) {
  const chip = card.querySelector("div.inline-flex.rounded-md") as HTMLElement
  const lines = Array.from(card.querySelectorAll("p")).map((p) => p.textContent ?? "")
  return { chip, label: chip?.textContent ?? "", lines }
}

function expectCard(card: HTMLElement, label: string, pair: Pair, note: string | null, findings?: number) {
  const { chip, label: got, lines } = readCard(card)
  expect(got).toBe(label)
  for (const cls of PAIR[pair]) expect(chip.className).toContain(cls)
  // no opacity on a label (S1: no opacity on any label or note)
  expect(chip.className).not.toMatch(/\bopacity-/)
  if (findings !== undefined) {
    expect(card.querySelector("span.text-2xl")?.textContent).toBe(String(findings))
    expect(lines[0]).toBe(findings === 1 ? "finding" : "findings")
  }
  if (note === null) {
    expect(lines.length).toBe(1) // the count line only: no note element
  } else {
    expect(lines.length).toBe(2)
    expect(lines[1]).toBe(note)
    expect(card.querySelectorAll("p")[1].className).toContain("text-muted-foreground")
  }
}

const NC1 = "1 check was not completed"
const NC3 = "3 checks were not completed"
const NOANS = "no target answered"
const CRASH = "the scanner stopped with an error"

// [findings, situation, label, pair, note]; the table row and column are named in the id.
type Cell = [string, string[], Situation, string, Pair, string | null]
const COMBINATIONS: Cell[] = [
  // worst CRITICAL
  ["CRITICAL/all done", ["CRITICAL"], "ok", "Critical", "critical", null],
  ["CRITICAL/1 nc", ["CRITICAL"], "nc1", "Critical", "critical", NC1],
  ["CRITICAL/3 nc", ["CRITICAL"], "nc3", "Critical", "critical", NC3],
  ["CRITICAL/no answer", ["CRITICAL"], "noanswer", "Critical", "critical", NOANS],
  ["CRITICAL/crashed", ["CRITICAL"], "crashed", "Critical", "critical", CRASH],
  ["CRITICAL/not run", ["CRITICAL"], "notrun", "Critical", "critical", null],
  ["CRITICAL/off", ["CRITICAL"], "off", "Critical", "critical", null],
  // worst HIGH
  ["HIGH/all done", ["HIGH", "LOW"], "ok", "At Risk", "high", null],
  ["HIGH/1 nc", ["HIGH"], "nc1", "At Risk", "high", NC1],
  ["HIGH/3 nc", ["HIGH"], "nc3", "At Risk", "high", NC3],
  ["HIGH/no answer", ["HIGH"], "noanswer", "At Risk", "high", NOANS],
  ["HIGH/crashed", ["HIGH"], "crashed", "At Risk", "high", CRASH],
  ["HIGH/not run", ["HIGH"], "notrun", "At Risk", "high", null],
  ["HIGH/off", ["HIGH"], "off", "At Risk", "high", null],
  // worst MEDIUM
  ["MEDIUM/all done", ["MEDIUM", "INFO"], "ok", "Needs Review", "warning", null],
  ["MEDIUM/1 nc", ["MEDIUM"], "nc1", "Needs Review", "warning", NC1],
  ["MEDIUM/3 nc", ["MEDIUM"], "nc3", "Needs Review", "warning", NC3],
  ["MEDIUM/no answer", ["MEDIUM"], "noanswer", "Needs Review", "warning", NOANS],
  ["MEDIUM/crashed", ["MEDIUM"], "crashed", "Needs Review", "warning", CRASH],
  ["MEDIUM/not run", ["MEDIUM"], "notrun", "Needs Review", "warning", null],
  ["MEDIUM/off", ["MEDIUM"], "off", "Needs Review", "warning", null],
  // worst LOW
  ["LOW/all done", ["LOW", "INFO"], "ok", "Low Risk", "low", null],
  ["LOW/1 nc", ["LOW"], "nc1", "Low Risk", "low", NC1],
  ["LOW/3 nc", ["LOW"], "nc3", "Low Risk", "low", NC3],
  ["LOW/no answer", ["LOW"], "noanswer", "Low Risk", "low", NOANS],
  ["LOW/crashed", ["LOW"], "crashed", "Low Risk", "low", CRASH],
  ["LOW/not run", ["LOW"], "notrun", "Low Risk", "low", null],
  ["LOW/off", ["LOW"], "off", "Low Risk", "low", null],
  // INFO only
  ["INFO/all done", ["INFO"], "ok", "Info only", "neutral", null],
  ["INFO/1 nc", ["INFO"], "nc1", "Incomplete", "warning", NC1],
  ["INFO/3 nc", ["INFO", "INFO"], "nc3", "Incomplete", "warning", NC3],
  ["INFO/no answer", ["INFO"], "noanswer", "Incomplete", "warning", NOANS],
  ["INFO/crashed", ["INFO"], "crashed", "Failed", "critical", CRASH],
  ["INFO/not run", ["INFO"], "notrun", "Info only", "neutral", null],
  ["INFO/off", ["INFO"], "off", "Info only", "neutral", null],
  // none, phase ran
  ["none ran/all done", [], "ok", "Ran", "neutral", null],
  ["none ran/1 nc", [], "nc1", "Incomplete", "warning", NC1],
  ["none ran/3 nc", [], "nc3", "Incomplete", "warning", NC3],
  // none, phase did not run
  ["none not run/skipped + reason", [], "notrun", "Skipped", "neutral", "an optional QUIRK component is not installed"],
  ["none off/not scanned", [], "off", "Not Scanned", "neutral", null],
  ["none/no answer", [], "noanswer", "Incomplete", "warning", NOANS],
  ["none/crashed", [], "crashed", "Failed", "critical", CRASH],
]

describe("IdentityPage cards: label, colour pair and note of every combination (DASH-17, S1)", () => {
  it.each(COMBINATIONS)("%s", async (_id, severities, situation, label, pair, note) => {
    const card = await renderCard(dataFor(severities, situation))
    // the count is of findings only
    expectCard(card, label, pair, note, severities.length)
  })
})

// Second table: no findings, phase did not run, rows recorded as not completed.
type Cell2 = [string, Record<string, unknown> | null, number, string, Pair, string | null]
const NOT_RUN_WITH_INCOMPLETE: Cell2[] = [
  ["invalid-config: Skipped, refused rows not counted", { status: "skipped", reason: "invalid-config", detail: "x" }, 2,
    "Skipped", "neutral", "an entry was refused as invalid configuration (never probed)"],
  ["another not-run reason, 2 nc", { status: "skipped", reason: "missing-extra", detail: "x" }, 2, "Incomplete", "warning", "2 checks were not completed"],
  ["disabled-by-config, 1 nc", { status: "skipped", reason: "disabled-by-config", detail: "x" }, 1, "Incomplete", "warning", NC1],
  ["no record of the phase, 1 nc", null, 1, "Incomplete", "warning", NC1],
  ["tried reason (auth-failed), 2 nc: the tried note wins", { status: "skipped", reason: "auth-failed", detail: "x" }, 2,
    "Incomplete", "warning", "credentials rejected"],
  ["empty reason, 1 nc", { status: "skipped", reason: null, detail: "Skip reason not classified" }, 1, "Incomplete", "warning", "reason not recorded"],
]

describe("IdentityPage cards: no findings, phase did not run, checks recorded as not completed (S1 second table)", () => {
  it.each(NOT_RUN_WITH_INCOMPLETE)("%s", async (_id, phase, count, label, pair, note) => {
    const card = await renderCard(dataFor([], "ok", count, phase))
    expectCard(card, label, pair, note, 0)
  })
})

// Reasons table of S1.
describe("IdentityPage cards: phase reason groups (no findings, nothing recorded as not completed)", () => {
  const REASONS: [string, Record<string, unknown>, string, Pair, string | null][] = [
    ["failed, no target answered", { status: "skipped", reason: "failed", detail: NO_ANSWER_DETAIL }, "Incomplete", "warning", NOANS],
    ["auth-failed", { status: "skipped", reason: "auth-failed", detail: "x" }, "Incomplete", "warning", "credentials rejected"],
    ["unexpected-response", { status: "skipped", reason: "unexpected-response", detail: "x" }, "Incomplete", "warning",
      "a target answered with something other than the expected document"],
    ["scanner-error", { status: "skipped", reason: "scanner-error", detail: "x" }, "Incomplete", "warning", "a target could not be assessed (scanner error)"],
    ["a reason nobody knows", { status: "skipped", reason: "brand-new-reason", detail: "x" }, "Incomplete", "warning", "brand-new-reason"],
    ["no reason recorded", { status: "skipped", reason: null, detail: "" }, "Incomplete", "warning", "reason not recorded"],
    ["the resume backfill (prior run, no reason)", { status: "skipped", reason: null, detail: "completed in prior run (resumed)" }, "Incomplete", "warning", "reason not recorded"],
    ["missing-extra", { status: "skipped", reason: "missing-extra", detail: "x" }, "Skipped", "neutral", "an optional QUIRK component is not installed"],
    ["missing-binary", { status: "skipped", reason: "missing-binary", detail: "x" }, "Skipped", "neutral", "a required tool is not installed"],
    ["no-eligible-targets", { status: "skipped", reason: "no-eligible-targets", detail: "x" }, "Skipped", "neutral", "no targets were configured for it"],
    ["missing-credentials", { status: "skipped", reason: "missing-credentials", detail: "x" }, "Skipped", "neutral", "missing credentials"],
    ["internal-target-refused", { status: "skipped", reason: "internal-target-refused", detail: "x" }, "Skipped", "neutral", "internal targets refused by server policy"],
    ["invalid-config", { status: "skipped", reason: "invalid-config", detail: "x" }, "Skipped", "neutral", "an entry was refused as invalid configuration (never probed)"],
    ["disabled-by-config", { status: "skipped", reason: "disabled-by-config", detail: "x" }, "Not Scanned", "neutral", null],
    ["a crash", { status: "skipped", reason: "failed", detail: "RuntimeError" }, "Failed", "critical", CRASH],
  ]
  it.each(REASONS)("%s", async (_id, phase, label, pair, note) => {
    const card = await renderCard(dataFor([], "ok", 0, phase))
    expectCard(card, label, pair, note, 0)
  })

  // D-35 / review WR-01: a "not run" reason whose detail says other targets gave no result.
  const MIXED = (n: number) =>
    `1 of ${n + 1} targets were refused by the internal-target guard (${n} more did not answer for other reasons): a (refused), b (unreachable)`
  it.each([
    ["one other target", MIXED(1), "internal targets refused by server policy; 1 other target gave no result"],
    ["three other targets", MIXED(3), "internal targets refused by server policy; 3 other targets gave no result"],
  ])("a policy reason with %s that gave no result reads Incomplete, not Skipped", async (_id, detail, note) => {
    const card = await renderCard(dataFor([], "ok", 0, { status: "skipped", reason: "internal-target-refused", detail }))
    expectCard(card, "Incomplete", "warning", note, 0)
  })

  it("a policy-refused phase that left another target without a result reads Incomplete, a phase refused as a whole stays Skipped", async () => {
    const mixed = await renderCard(dataFor([], "ok", 0, { status: "skipped", reason: "internal-target-refused", detail: MIXED(1) }))
    expectCard(mixed, "Incomplete", "warning", "internal targets refused by server policy; 1 other target gave no result", 0)
    cleanup()
    const whole = await renderCard(dataFor([], "ok", 0, {
      status: "skipped", reason: "internal-target-refused",
      detail: "2 of 2 targets were refused by the internal-target guard: a (refused), b (refused)",
    }))
    expectCard(whole, "Skipped", "neutral", "internal targets refused by server policy", 0)
  })

  it("missing credentials with another target that gave no result also reads Incomplete", async () => {
    const detail = "1 of 2 targets had no usable credentials (1 more did not answer for other reasons): a (missing_credentials), b (unreachable)"
    const card = await renderCard(dataFor([], "ok", 0, { status: "skipped", reason: "missing-credentials", detail }))
    expectCard(card, "Incomplete", "warning", "missing credentials; 1 other target gave no result", 0)
  })

  it.each([
    ["refused as a whole", "internal-target-refused", "2 of 2 targets were refused by the internal-target guard: a (refused), b (refused)", "internal targets refused by server policy"],
    ["only invalid-config entries", "invalid-config", "2 of 2 targets were refused as invalid configuration (never probed): a (invalid_config), b (invalid_config)", "an entry was refused as invalid configuration (never probed)"],
    ["refused beside an invalid-config entry", "internal-target-refused", "1 of 1 targets were refused by the internal-target guard (plus 1 entry refused as invalid configuration): a (refused), b (invalid_config)", "internal targets refused by server policy"],
  ])("%s stays Skipped", async (_id, reason, detail, note) => {
    const card = await renderCard(dataFor([], "ok", 0, { status: "skipped", reason, detail }))
    expectCard(card, "Skipped", "neutral", note, 0)
  })

  it("no coverage at all reads Not Scanned", async () => {
    const card = await renderCard({ identity_findings: [] })
    expectCard(card, "Not Scanned", "neutral", null, 0)
  })

  it("coverage that was not recorded reads Not Scanned", async () => {
    const card = await renderCard({ identity_findings: [], coverage: { recorded: false, ran: 0, skipped: 0, phases: [] } })
    expectCard(card, "Not Scanned", "neutral", null, 0)
  })

  it("a pushed scan with no coverage and one failed check reads Incomplete, not Not Scanned", async () => {
    const card = await renderCard({ identity_findings: [], identity_checks: [{ protocol: "KERBEROS", incomplete_count: 1 }] })
    expectCard(card, "Incomplete", "warning", NC1, 0)
  })
})

describe("IdentityPage cards: other rules of S1", () => {
  it("a missing identity_checks field is read as an empty list (an old payload)", async () => {
    const data = dataFor(["MEDIUM"], "ok") as Record<string, unknown>
    delete data.identity_checks
    const card = await renderCard(data)
    expectCard(card, "Needs Review", "warning", null, 1)
  })

  it("a severity the page does not know reads Needs Review", async () => {
    const card = await renderCard(dataFor(["SEVERE"], "ok"))
    expectCard(card, "Needs Review", "warning", null, 1)
  })

  it("the count line says findings (plural) for 2 and for 0", async () => {
    const card = await renderCard(dataFor(["LOW", "LOW"], "nc3"))
    expectCard(card, "Low Risk", "low", NC3, 2)
  })

  it("an incomplete count of another protocol does not touch this card", async () => {
    const data = dataFor(["LOW"], "ok") as Record<string, unknown>
    data.identity_checks = [{ protocol: "ADCS", incomplete_count: 4 }]
    const card = await renderCard(data)
    expectCard(card, "Low Risk", "low", null, 1)
  })

  it("the word Clean is nowhere on the page, whatever the findings", async () => {
    for (const sev of ["MEDIUM", "LOW", "INFO"]) {
      cleanup()
      await renderCard(dataFor([sev], "ok"))
      expect(screen.queryByText(/clean/i)).not.toBeInTheDocument()
    }
  })
})

describe("IdentityPage empty state names the Incomplete cards (U-03)", () => {
  const phase = (n: string, label: string, over: Record<string, unknown> = {}) => ({
    phase_name: n, label, status: "ran", reason: null, detail: "", duration_sec: 1, ...over,
  })
  const ALL = [
    ["kerberos_scanning", "Kerberos"], ["saml_scanning", "SAML"], ["jwt_scanning", "JWT"],
    ["dnssec_scanning", "DNSSEC"], ["smime_scanning", "S/MIME"], ["adcs_scanning", "AD CS"],
  ]

  it("puts the sentence before the existing text, naming the Incomplete cards in card order", async () => {
    const phases = ALL.map(([n, l]) =>
      n === "saml_scanning" ? phase(n, l, { status: "skipped", reason: "failed", detail: NO_ANSWER_DETAIL }) : phase(n, l))
    scanDataReturn = {
      data: {
        identity_findings: [],
        identity_checks: [{ protocol: "ADCS", incomplete_count: 1 }],
        coverage: { recorded: true, ran: 5, skipped: 1, phases },
      },
      loading: false, error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    expect(screen.getByText(
      "Some checks were not completed (SAML/OIDC, AD CS), so their result is not known. Skipped: no target answered (SAML)",
      { exact: false },
    )).toBeInTheDocument()
  })

  it("names no card when none is Incomplete, and not an invalid-config Skipped card", async () => {
    const phases = ALL.map(([n, l]) =>
      n === "kerberos_scanning" ? phase(n, l, { status: "skipped", reason: "invalid-config", detail: "1 of 1 entry refused" }) : phase(n, l))
    scanDataReturn = {
      data: {
        identity_findings: [],
        identity_checks: [{ protocol: "KERBEROS", incomplete_count: 2 }],
        coverage: { recorded: true, ran: 5, skipped: 1, phases },
      },
      loading: false, error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    expect(screen.queryByText(/Some checks were not completed/)).not.toBeInTheDocument()
  })

  it("does not show the sentence when there are findings (the table is shown instead)", async () => {
    scanDataReturn = {
      data: dataFor(["INFO"], "nc1"),
      loading: false, error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    expect(screen.queryByText(/Some checks were not completed/)).not.toBeInTheDocument()
  })
})

// Review WR-03: each card finds its phase by the name run_scan.py writes. The names are written out here
// (they are the PhaseRecorder names at run_scan.py: "<protocol>_scanning"), so a renamed entry of
// PROTOCOL_PHASES in identity.tsx leaves that card at Not Scanned and this test red.
describe("IdentityPage cards: every protocol finds its phase record by the name run_scan writes", () => {
  const NAMES: [string, string, string][] = [
    ["Kerberos", "kerberos_scanning", "KERBEROS"],
    ["SAML/OIDC", "saml_scanning", "SAML"],
    ["JWT/JWKS", "jwt_scanning", "JWT"],
    ["DNSSEC", "dnssec_scanning", "DNSSEC"],
    ["S/MIME", "smime_scanning", "SMIME"],
    ["AD CS", "adcs_scanning", "ADCS"],
  ]
  it.each(NAMES)("%s reads its phase %s", async (title, phaseName) => {
    scanDataReturn = {
      data: {
        identity_findings: [],
        coverage: {
          recorded: true, ran: 0, skipped: 1,
          phases: [{ phase_name: phaseName, label: title, duration_sec: null, status: "skipped", reason: "missing-extra", detail: "x" }],
        },
      },
      loading: false,
      error: null,
    }
    const { IdentityPage } = await import("@/pages/identity")
    render(<IdentityPage />)
    const card = screen.getByText(title).closest('[class*="rounded-xl"]') as HTMLElement
    expect(readCard(card).label).toBe("Skipped")
    expect(readCard(card).lines[1]).toBe("an optional QUIRK component is not installed")
  })
})
