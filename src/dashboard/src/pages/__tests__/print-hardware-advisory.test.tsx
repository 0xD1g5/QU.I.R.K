/**
 * Phase 259 D-08 / D-10 / HWCVE-04: the dashboard Export PDF (/print) carries the
 * Hardware PQC Advisory the CLI report has. The CLI's render_hardware_section is
 * canonical; tests/test_print_hardware_advisory_parity.py pins the strings and
 * asserts the same expected_rows (from the shared hand-written fixture) against it.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/react"
import { readFileSync } from "node:fs"
import path from "node:path"
import {
  BRIDGE_CAVEAT,
  CVE_SECTION_NOTE,
  CVE_STALENESS_THRESHOLD_DAYS,
  HARDWARE_ADVISORY_CAPTION,
  HARDWARE_ADVISORY_COLUMNS,
  HARDWARE_ADVISORY_HEADING,
  NOT_IN_SCORE_TEXT,
  OTICS_ABORT_CAVEAT,
  PARTIAL_SCAN_BANNER,
  tierRank,
} from "@/pages/hardware-advisory-strings"
import { CVE_NO_MATCH_TEXT, CVE_NOT_COMPARED_TEXT } from "@/pages/hardware-badge-labels"

type Wire = Record<string, unknown>
type Fixture = {
  cve_snapshot_stale: boolean
  cve_last_verified: string
  devices: Wire[]
  expected_rows: string[][]
}

const FIXTURE: Fixture = JSON.parse(
  readFileSync(
    path.resolve(__dirname, "../../../../../tests/fixtures/print_hardware_advisory_rows.json"),
    "utf-8",
  ),
)

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: true,
  error: null,
}
const qrammReturn = { scoreResult: null, complianceRows: null, loading: false, error: null }

vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))
vi.mock("@/hooks/useQRAMMPrintData", () => ({ useQRAMMPrintData: () => qrammReturn }))

function scan(extra: Record<string, unknown>) {
  return {
    meta: { scan_id: "1", scanned_at: "2026-12-09T12:00:00Z", total_endpoints: 4, total_findings: 0 },
    score: {
      score: 50,
      rating: "FAIR",
      rating_cap_reason: null,
      subscores: { hygiene: 1, modern_tls: 1, identity_trust: 1, agility_signals: 1, data_at_rest: 1, data_in_motion: 1 },
      drivers: [],
    },
    confidence: { confidence_score: 64, confidence_rating: "LOW", factor_breakdown: {} },
    findings: [],
    certificates: [],
    cbom_components: [],
    roadmap: { nodes: [], edges: [] },
    identity_findings: [],
    motion_findings: [],
    dar_findings: [],
    hardware_devices: [],
    excluded_cert_count: 0,
    projected_score: null,
    ...extra,
  }
}

async function renderWith(extra: Record<string, unknown>) {
  scanDataReturn = { data: scan(extra), loading: false, error: null }
  const { PrintPage } = await import("@/pages/print")
  return render(<PrintPage />)
}

function renderFixture(overrides: Record<string, unknown> = {}) {
  return renderWith({
    hardware_findings: FIXTURE.devices,
    cve_snapshot_stale: FIXTURE.cve_snapshot_stale,
    cve_last_verified: FIXTURE.cve_last_verified,
    ...overrides,
  })
}

const SECTION = '[data-testid="print-hardware-advisory"]'
const BODY = '[data-testid="print-hardware-advisory-body"]'

function bodyRows(container: HTMLElement): string[][] {
  return Array.from(container.querySelectorAll(`${SECTION} tbody tr`)).map((tr) =>
    Array.from(tr.querySelectorAll("td")).map((td) => td.textContent ?? ""),
  )
}

function bodyParagraphs(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll(`${BODY} p`)).map((p) => p.textContent ?? "")
}

const STALENESS_TEXT = `CVE snapshot last verified ${FIXTURE.cve_last_verified} — may be outdated (re-verified every ${CVE_STALENESS_THRESHOLD_DAYS} days).`

afterEach(() => {
  cleanup()
  document.body.removeAttribute("data-ready")
})

describe("PrintPage Hardware PQC Advisory (HWCVE-04)", () => {
  it("omits the Hardware PQC Advisory section when there are no hardware findings", async () => {
    const { container } = await renderWith({ hardware_findings: [], cve_snapshot_stale: true, cve_last_verified: "2026-12-06" })
    expect(container.querySelector(SECTION)).toBeNull()
    expect(container.textContent).not.toContain(HARDWARE_ADVISORY_HEADING)
    cleanup()
    // An older payload with no hardware_findings key at all is also empty, not a crash.
    const again = await renderWith({ hardware_findings: undefined })
    expect(again.container.querySelector(SECTION)).toBeNull()
    expect(again.container.querySelector("h2")).not.toBeNull()
  })

  it("renders the Hardware PQC Advisory section with rows in CLI tier order", async () => {
    const { container } = await renderFixture()
    const section = container.querySelector(SECTION)
    expect(section).not.toBeNull()
    expect(section!.querySelector("h2")!.textContent).toBe(HARDWARE_ADVISORY_HEADING)
    expect(section!.textContent).toContain(NOT_IN_SCORE_TEXT)
    // Placed after Migration Roadmap and before QRAMM, as the CLI report orders it.
    const headings = Array.from(container.querySelectorAll("h2")).map((h) => h.textContent)
    const at = headings.indexOf(HARDWARE_ADVISORY_HEADING)
    expect(headings[at - 1]).toBe("Migration Roadmap")
    expect(headings[at + 1]).toBe("QRAMM Governance Assessment")
    const headers = Array.from(section!.querySelectorAll("thead th")).map((th) => th.textContent)
    expect(headers).toEqual([...HARDWARE_ADVISORY_COLUMNS])
    // The fixture's devices arrive Tier 3, Tier 1, Tier N/A, Tier 2, Tier 3.
    expect(bodyRows(container).map((r) => r[0])).toEqual(["Tier 1", "Tier 2", "Tier 3", "Tier 3", "Tier N/A"])
  })

  it("renders the fixture rows with the same visible cell texts as the CLI report", async () => {
    const { container } = await renderFixture()
    expect(bodyRows(container)).toEqual(FIXTURE.expected_rows)
    expect(bodyParagraphs(container)).toEqual([
      `${HARDWARE_ADVISORY_CAPTION} ${BRIDGE_CAVEAT}`,
      OTICS_ABORT_CAVEAT,
      CVE_SECTION_NOTE,
      STALENESS_TEXT,
    ])
    expect(container.querySelector(SECTION)!.innerHTML).not.toContain("<script")
  })

  it("shows matched, no-match, not-compared and not-attempted CVE cells distinctly", async () => {
    const { container } = await renderFixture()
    const cveCells = Array.from(container.querySelectorAll(`${SECTION} tbody tr`)).map(
      (tr) => tr.querySelectorAll("td")[12],
    )
    // Tier 1 Cisco: matched — a count badge plus one NVD link per CVE.
    const links = Array.from(cveCells[0].querySelectorAll("a")).map((a) => [a.textContent, a.getAttribute("href")])
    expect(links).toEqual([
      ["CVE-2016-6382", "https://nvd.nist.gov/vuln/detail/CVE-2016-6382"],
      ["CVE-2017-12240", "https://nvd.nist.gov/vuln/detail/CVE-2017-12240"],
    ])
    expect(cveCells[0].querySelector(".badge")!.textContent).toBe("2 CVEs (high)")
    // Tier 2 Palo Alto: cve_attempted false — not attempted, em dash.
    expect(cveCells[1].textContent).toBe("—")
    // Tier 3 Fortinet: attempted, nothing matched.
    expect(cveCells[2].textContent).toBe(CVE_NO_MATCH_TEXT)
    expect(cveCells[2].querySelector("a")).toBeNull()
    // Tier 3 Juniper: attempted, version not compared (259 review WR-05) — never "no match".
    expect(cveCells[3].textContent).toBe(CVE_NOT_COMPARED_TEXT)
    expect(cveCells[3].textContent).not.toBe(CVE_NO_MATCH_TEXT)
    // Tier N/A unknown vendor: cve_attempted null — not attempted, em dash.
    expect(cveCells[4].textContent).toBe("—")
  })

  it("shows the CVE staleness caveat only when cve_snapshot_stale is true", async () => {
    const stale = await renderFixture({ cve_snapshot_stale: true })
    expect(bodyParagraphs(stale.container)).toContain(STALENESS_TEXT)
    cleanup()
    const fresh = await renderFixture({ cve_snapshot_stale: false })
    expect(bodyParagraphs(fresh.container).some((p) => p.startsWith("CVE snapshot last verified"))).toBe(false)
    cleanup()
    const absent = await renderFixture({ cve_snapshot_stale: undefined })
    expect(bodyParagraphs(absent.container).some((p) => p.startsWith("CVE snapshot last verified"))).toBe(false)
  })

  it("renders the partial-scan banner outside the advisory body", async () => {
    const { container } = await renderFixture()
    const section = container.querySelector(SECTION)!
    const banner = section.querySelector(".partial-scan-banner")
    expect(banner).not.toBeNull()
    expect(banner!.textContent).toBe(PARTIAL_SCAN_BANNER)
    expect(section.querySelector(BODY)!.contains(banner)).toBe(false)
    cleanup()
    const none = await renderFixture({
      hardware_findings: FIXTURE.devices.map((d) => ({ ...d, is_partial_scan: false })),
    })
    expect(none.container.querySelector(`${SECTION} .partial-scan-banner`)).toBeNull()
  })

  it("omits the bridge, OT abort and CVE notes when no device triggers them", async () => {
    const quiet = FIXTURE.devices.map((d) => ({
      ...d,
      bridge_status: null,
      modbus_probe_state: null,
      bacnet_probe_state: null,
      cve_attempted: null,
      cve_matches: null,
    }))
    const { container } = await renderFixture({ hardware_findings: quiet, cve_snapshot_stale: false })
    expect(bodyParagraphs(container)).toEqual([HARDWARE_ADVISORY_CAPTION])
  })

  it("ranks an unknown or prototype-named tier last, never NaN (259 review IN-04)", () => {
    expect(tierRank("Tier 1")).toBe(0)
    expect(tierRank("Tier N/A")).toBe(3)
    expect(tierRank("Tier 9")).toBe(99)
    expect(tierRank(null)).toBe(99)
    for (const key of ["toString", "constructor", "hasOwnProperty", "__proto__", "valueOf"]) {
      expect(tierRank(key)).toBe(99)
    }
  })
})
