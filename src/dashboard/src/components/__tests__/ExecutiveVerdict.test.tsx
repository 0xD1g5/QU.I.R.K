import { describe, it, expect } from "vitest"
import { render, screen, cleanup } from "@testing-library/react"
import { ExecutiveVerdict } from "../ExecutiveVerdict"
import type { ScanLatestResponse } from "@/types/api"
import scoreStrings from "@/lib/score-strings.json"

function makeData(overrides: Partial<ScanLatestResponse> = {}): ScanLatestResponse {
  return {
    meta: { scan_id: "t1", total_endpoints: 10, total_findings: 3 },
    score: {
      score: 42,
      rating: "POOR",
      subscores: {
        hygiene: 10,
        modern_tls: 8,
        identity_trust: 12,
        agility_signals: 5,
        data_at_rest: 18,
        data_in_motion: 9,
      },
      drivers: [
        { id: "weak-cipher", impact: -10, description: "Weak cipher suites on 2 endpoints" },
        { id: "no-ear", impact: -8, description: "Database encryption at rest not confirmed" },
        { id: "good-thing", impact: 4, description: "Modern TLS on most hosts" },
      ],
    },
    confidence: { confidence_score: 85, confidence_rating: "HIGH", factor_breakdown: {} },
    findings: [
      { id: 1, finding_key: "1".repeat(64), host: "a", port: 443, severity: "CRITICAL", title: "x", quantum_risk: "Vulnerable", quantum_risk_class: "Vulnerable" },
      { id: 2, finding_key: "2".repeat(64), host: "b", port: 443, severity: "HIGH", title: "y", quantum_risk: "At Risk", quantum_risk_class: "At Risk" },
      { id: 3, finding_key: "3".repeat(64), host: "c", port: 22, severity: "MEDIUM", title: "z", quantum_risk: "Vulnerable", quantum_risk_class: "Vulnerable" },
    ],
    certificates: [],
    cbom_components: [],
    roadmap: {
      nodes: [
        { id: "n1", title: "Disable TLS 1.0/1.1", timeframe: "0-30 days", phase: "NOW", why: "Deprecated and exploitable.", score_lift: null },
        { id: "n2", title: "Remove RC4", timeframe: "0-30 days", phase: "NOW", why: "Cryptographically broken.", score_lift: null },
        { id: "n3", title: "PQC migration", timeframe: "90+ days", phase: "LATER", why: "Long-term.", score_lift: null },
      ],
      edges: [],
    },
    identity_findings: [],
    motion_findings: [],
    dar_findings: [],
    // Phase 194 landing adaptation (Task 1, D-10): fields added to
    // ScanLatestResponse since this spike's test was written 7 months ago
    // (Phase 128 HWCOMPAT-07, Phase 134 CBOM-02, Phase 194 DASH-09).
    hardware_findings: [],
    hardware_devices: [],
    excluded_cert_count: 0,
    projected_score: null,
    ...overrides,
  }
}

const NOT_COMPUTED_TEXT = scoreStrings.not_computed_statement
const NO_RATING_TEXT = "Verdict not available: no recognised rating was stored with this scan."

function sentence(): string {
  const p = document.querySelector("[aria-label='Quantum readiness verdict'] p")
  return p?.textContent ?? ""
}

describe("ExecutiveVerdict", () => {
  it("renders the score, band, and harvest-now framing", () => {
    render(<ExecutiveVerdict data={makeData()} />)
    expect(screen.getByText("42")).toBeInTheDocument()
    expect(screen.getByText("NOT QUANTUM-READY")).toBeInTheDocument()
    // 2 of 3 findings have class "Vulnerable" → harvest-now count (279 D-18: counted by class, not text)
    expect(screen.getByText(/exposed to harvest-now-decrypt-later/i)).toBeInTheDocument()
    expect(sentence()).toBe(
      "2 of your 3 findings are harvest-now risks, protected by classical crypto that a quantum computer could break later. Another 1 is at risk: it uses a hash, cipher or key exchange that is already weak today.",
    )
  })

  it("surfaces the top negative drivers, sorted, positives excluded", () => {
    render(<ExecutiveVerdict data={makeData()} />)
    expect(screen.getByText(/Weak cipher suites/)).toBeInTheDocument()
    expect(screen.getByText("-10 pts")).toBeInTheDocument()
    expect(screen.getByText("-8 pts")).toBeInTheDocument()
    // The positive driver must not be presented as a cost.
    expect(screen.queryByText(/Modern TLS on most hosts/)).not.toBeInTheDocument()
  })

  it("lists only NOW roadmap actions as 'start here' with cost-of-inaction", () => {
    render(<ExecutiveVerdict data={makeData()} />)
    expect(screen.getByText("Disable TLS 1.0/1.1")).toBeInTheDocument()
    expect(screen.getByText("Remove RC4")).toBeInTheDocument()
    expect(screen.queryByText("PQC migration")).not.toBeInTheDocument()
    expect(screen.getAllByText(/If you do nothing:/).length).toBe(2)
  })

  it("shows the resilient verdict when rating is EXCELLENT and no harvest-now findings", () => {
    render(
      <ExecutiveVerdict
        data={makeData({
          score: { ...makeData().score, score: 88, rating: "EXCELLENT" },
          findings: [{ id: 1, finding_key: "4".repeat(64), host: "a", port: 443, severity: "LOW", title: "x", quantum_risk: "Safe", quantum_risk_class: "Safe" }],
        })}
      />,
    )
    expect(screen.getByText("QUANTUM-READY")).toBeInTheDocument()
    expect(screen.getByText(/largely resilient/i)).toBeInTheDocument()
  })

  // D-07: band mapping — all six enum values must map to the correct
  // tone/label, and the band must be driven by `rating` alone.
  it.each([
    ["EXCELLENT", "QUANTUM-READY"],
    ["GOOD", "QUANTUM-READY"],
    ["MODERATE", "PARTIALLY READY"],
    ["FAIR", "PARTIALLY READY"],
    ["POOR", "NOT QUANTUM-READY"],
  ] as const)("maps rating %s to band label %s", (rating, label) => {
    render(<ExecutiveVerdict data={makeData({ score: { ...makeData().score, rating } })} />)
    expect(screen.getByText(label)).toBeInTheDocument()
  })

  it("renders the honest-absence card for NOT_ASSESSED, with no band label", () => {
    render(
      <ExecutiveVerdict
        data={makeData({ score: { ...makeData().score, rating: "NOT_ASSESSED" } })}
      />,
    )
    expect(screen.getByText(NOT_COMPUTED_TEXT)).toBeInTheDocument()
    expect(screen.queryByText(NO_RATING_TEXT)).not.toBeInTheDocument()
    expect(screen.queryByText(/pre-v5\.21/)).not.toBeInTheDocument()
    expect(screen.queryByText("QUANTUM-READY")).not.toBeInTheDocument()
    expect(screen.queryByText("PARTIALLY READY")).not.toBeInTheDocument()
    expect(screen.queryByText("NOT QUANTUM-READY")).not.toBeInTheDocument()
  })

  // D-20 / RESEARCH Pitfall 3: `rating: null` (the genuinely-absent-key
  // case) must be tested independently from NOT_ASSESSED — a scan whose
  // rating was never computed is a distinct condition from one the backend
  // explicitly marked NOT_ASSESSED, even though both render the same card.
  it("renders the honest-absence card for rating: null, with no band label", () => {
    render(<ExecutiveVerdict data={makeData({ score: { ...makeData().score, rating: null } })} />)
    expect(screen.getByText(NO_RATING_TEXT)).toBeInTheDocument()
    expect(screen.queryByText(NOT_COMPUTED_TEXT)).not.toBeInTheDocument()
    expect(screen.queryByText(/pre-v5\.21/)).not.toBeInTheDocument()
    expect(screen.queryByText("QUANTUM-READY")).not.toBeInTheDocument()
    expect(screen.queryByText("PARTIALLY READY")).not.toBeInTheDocument()
    expect(screen.queryByText("NOT QUANTUM-READY")).not.toBeInTheDocument()
  })

  it("renders the honest-absence card for an unrecognized future rating value", () => {
    render(
      <ExecutiveVerdict data={makeData({ score: { ...makeData().score, rating: "SUPERB" } })} />,
    )
    expect(screen.getByText(NO_RATING_TEXT)).toBeInTheDocument()
    expect(screen.queryByText(NOT_COMPUTED_TEXT)).not.toBeInTheDocument()
  })

  it.each(["", "BOGUS"])("renders the no-rating sentence for rating %j", (rating) => {
    render(<ExecutiveVerdict data={makeData({ score: { ...makeData().score, rating } })} />)
    expect(screen.getByText(NO_RATING_TEXT)).toBeInTheDocument()
    expect(screen.queryByText(NOT_COMPUTED_TEXT)).not.toBeInTheDocument()
    expect(screen.queryByText(/pre-v5\.21/)).not.toBeInTheDocument()
  })

  it("renders the cap-reason note when rating_cap_reason is present", () => {
    render(
      <ExecutiveVerdict
        data={makeData({
          score: {
            ...makeData().score,
            rating_cap_reason: "capped by unencrypted database traffic",
          },
        })}
      />,
    )
    expect(
      screen.getByText("Score capped: capped by unencrypted database traffic"),
    ).toBeInTheDocument()
  })

  // Phase 258 D-12 / A-01: the MEDIUM ceiling reason arrives from the API,
  // built from score-strings.json's generated template. The verdict renders
  // it verbatim (after the existing "Score capped:" lead) and never re-words it.
  it("verdict renders the MEDIUM ceiling reason verbatim", () => {
    const reason = scoreStrings.medium_ceiling_reason_template
      .replace("{count}", "3")
      .replace("{plural}", "s")
      .replace("{ceiling}", "95")
    expect(reason).toBe("3 open MEDIUM findings — score limited to 95")
    render(
      <ExecutiveVerdict
        data={makeData({
          score: { ...makeData().score, score: 95, rating: "EXCELLENT", rating_cap_reason: reason },
        })}
      />,
    )
    expect(screen.getByText(`Score capped: ${reason}`)).toBeInTheDocument()
  })

  it("renders no cap-reason text when rating_cap_reason is null", () => {
    render(
      <ExecutiveVerdict
        data={makeData({ score: { ...makeData().score, rating_cap_reason: undefined } })}
      />,
    )
    expect(screen.queryByText(/Score capped:/)).not.toBeInTheDocument()
  })

  // WR-02: `score` and `rating` are independent nullables in the type
  // contract. A recognized rating (GOOD) paired with a null score must not
  // render a blank headline number — the band still shows (D-07) and the
  // missing number falls back to an em-dash rather than an empty node.
  it("renders an em-dash headline when rating is present but score is null", () => {
    render(
      <ExecutiveVerdict data={makeData({ score: { ...makeData().score, score: null, rating: "GOOD" } })} />,
    )
    // Band still derives from the rating (D-07).
    expect(screen.getByText("QUANTUM-READY")).toBeInTheDocument()
    // Honest-absence fallback for the number, not a blank node. The em-dash
    // is unique to the headline in this component.
    expect(screen.getByText("—")).toBeInTheDocument()
  })

  // D-07 regression guard: a high raw score with a POOR rating must still
  // render the vulnerable band — proving the band follows `rating`, not
  // the score number.
  it("renders the vulnerable band for a high score paired with a POOR rating", () => {
    render(
      <ExecutiveVerdict data={makeData({ score: { ...makeData().score, score: 91, rating: "POOR" } })} />,
    )
    expect(screen.getByText("91")).toBeInTheDocument()
    expect(screen.getByText("NOT QUANTUM-READY")).toBeInTheDocument()
  })
})

// Phase 279 plan 05 (D-08, D-18): counts come from quantum_risk_class, never from the sentence.
describe("ExecutiveVerdict sentence by class (DASH-19)", () => {
  type Row = { cls: string | null; text?: string }
  function rows(h: number, a: number, other: number): Row[] {
    return [
      ...Array.from({ length: h }, () => ({ cls: "Vulnerable", text: "RSA key exchange, quantum-vulnerable" })),
      ...Array.from({ length: a }, () => ({ cls: "At Risk", text: "Weak hash" })),
      ...Array.from({ length: other }, () => ({ cls: null, text: "Not a quantum risk: NULL suite" })),
    ]
  }
  function render279(list: Row[]) {
    const findings = list.map((r, i) => ({
      id: i + 1,
      finding_key: (i + 1).toString(16).padStart(64, "0"),
      host: `h${i}`,
      port: 443,
      severity: "HIGH",
      title: `f${i}`,
      quantum_risk: r.text,
      quantum_risk_class: r.cls,
    }))
    return render(<ExecutiveVerdict data={makeData({ findings })} />)
  }
  const TAIL = "protected by classical crypto that a quantum computer could break later."
  const WEAK = "a hash, cipher or key exchange that is already weak today."

  it.each([
    [2, 0, 0, `2 of your 2 findings are harvest-now risks, ${TAIL}`],
    [1, 0, 1, `1 of your 2 findings is a harvest-now risk, ${TAIL}`],
    [1, 0, 0, `1 of your 1 finding is a harvest-now risk, ${TAIL}`],
    [2, 1, 1, `2 of your 4 findings are harvest-now risks, ${TAIL} Another 1 is at risk: it uses ${WEAK}`],
    [1, 2, 0, `1 of your 3 findings is a harvest-now risk, ${TAIL} Another 2 are at risk: they use ${WEAK}`],
    [0, 2, 1, `2 of your 3 findings are at risk: they use ${WEAK} No finding is classed as a harvest-now risk.`],
    [0, 1, 1, `1 of your 2 findings is at risk: it uses ${WEAK} No finding is classed as a harvest-now risk.`],
    [0, 1, 0, `1 of your 1 finding is at risk: it uses ${WEAK} No finding is classed as a harvest-now risk.`],
    [0, 0, 2, "2 findings across the inventory. No finding is classed as a harvest-now risk."],
    [0, 0, 1, "1 finding across the inventory. No finding is classed as a harvest-now risk."],
  ])("h=%i a=%i other=%i gives the whole sentence", (h, a, other, expected) => {
    render279(rows(h, a, other))
    expect(sentence()).toBe(expected)
  })

  it("never says there is no exposure when at-risk findings exist, and drops the old reassurance", () => {
    render279(rows(0, 3, 0))
    expect(sentence()).not.toContain("No immediate harvest-now exposure detected")
    expect(sentence()).toContain("3 of your 3 findings are at risk")
  })

  it("counts a NULL-suite finding (no class) in the total only, and a DSA finding as harvest-now", () => {
    render279([
      { cls: null, text: "Not a quantum risk: NULL suite" },
      { cls: "Vulnerable", text: "DSA" },
    ])
    expect(sentence().startsWith("1 of your 2 findings is a harvest-now risk")).toBe(true)
  })

  it("does not read the sentence: a text that says Vulnerable or risk without a class counts for nothing", () => {
    render279([
      { cls: null, text: "Vulnerable to Shor" },
      { cls: null, text: "At Risk" },
    ])
    expect(sentence()).toBe("2 findings across the inventory. No finding is classed as a harvest-now risk.")
  })

  it("treats an older server payload with no class field as h=0 and a=0", () => {
    const findings = [
      { id: 1, finding_key: "1".repeat(64), host: "a", port: 443, severity: "HIGH", title: "x", quantum_risk: "Vulnerable" },
      { id: 2, finding_key: "2".repeat(64), host: "b", port: 443, severity: "HIGH", title: "y", quantum_risk: "At Risk" },
    ]
    render(<ExecutiveVerdict data={makeData({ findings })} />)
    // Review IN-01: with no class field at all nothing was classed by anyone, so the sentence says only the total
    // and does not claim that no finding is a harvest-now risk.
    expect(sentence()).toBe("2 findings across the inventory.")
    expect(sentence()).not.toContain("harvest-now")
  })

  it("one finding with the class key, even null, makes the 'No finding is classed' claim true again", () => {
    const base = { finding_key: "1".repeat(64), host: "a", port: 443, severity: "HIGH", title: "x", quantum_risk: "x" }
    const findings = [{ id: 1, ...base, quantum_risk_class: null }, { id: 2, ...base, finding_key: "2".repeat(64) }]
    render(<ExecutiveVerdict data={makeData({ findings })} />)
    expect(sentence()).toBe("2 findings across the inventory. No finding is classed as a harvest-now risk.")
  })

  it("sets the word harvest-now in semibold foreground with no inline colour", () => {
    render279(rows(2, 1, 0))
    const spans = Array.from(document.querySelectorAll("p span")).filter((s) => s.textContent === "harvest-now")
    expect(spans.length).toBe(1)
    expect(spans[0].className).toContain("font-semibold")
    expect(spans[0].className).toContain("text-foreground")
    expect(spans[0].getAttribute("style")).toBeNull()
  })

  it("leaves the lead line to h: at-risk findings alone do not make it a harvest-now lead", () => {
    render279(rows(0, 2, 0))
    expect(screen.getByText("This environment has quantum-readiness gaps to close.")).toBeInTheDocument()
    cleanup()
    render279(rows(1, 0, 0))
    expect(screen.getByText("This environment is exposed to harvest-now-decrypt-later attacks today.")).toBeInTheDocument()
  })
})
