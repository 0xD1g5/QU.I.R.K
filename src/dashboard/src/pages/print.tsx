import { useEffect, useState } from "react"
import { useScanData } from "@/hooks/useScanData"
import { useQRAMMPrintData } from "@/hooks/useQRAMMPrintData"
import type { FindingItem, CertItem, CbomComponent, RoadmapNode, HardwareFinding } from "@/types/api"
import type { QRAMMScoreResponse, QRAMMComplianceMapRow } from "@/types/api"
import { extractCN } from "@/lib/cert-parse"
import { formatScanDateTime, formatDateOnly } from "@/lib/datetime"
import { formatScoreNumber } from "@/lib/utils"
import { phaseRecordText } from "@/lib/coverage-reason"
import { coverageHeadline } from "@/lib/coverage-reason"
import {
  stateFromCoverageStatus,
  ASSESSMENT_LABEL,
  ASSESSMENT_PRINT_CLASS,
  QRAMM_COVERAGE_SENTENCE,
  dimensionsAssessedLabel,
  dimensionStateFromRows,
  unansweredAreasFromRows,
  unansweredAreasSentence,
  overallDisplayState,
  overallMaturityLabel,
  suppressedOverallLabel,
  type OverallDisplayState,
  type AssessmentState,
} from "@/lib/qramm-assessment"
import quirkLogoUrl from "@/assets/brand/quirk-logo.svg"
import { CalibrationNote } from "@/components/CalibrationNote"
import {
  bacnetLabel,
  cveNoMatchText,
  bridgeLabel,
  modbusLabel,
  snmpLabel,
} from "@/pages/hardware-badge-labels"
import {
  ABORTED_PROBE_STATES,
  BRIDGE_CAVEAT,
  CVE_SECTION_NOTE,
  HARDWARE_ADVISORY_CAPTION,
  HARDWARE_ADVISORY_COLUMNS,
  HARDWARE_ADVISORY_HEADING,
  NOT_IN_SCORE_TEXT,
  OTICS_ABORT_CAVEAT,
  PARTIAL_SCAN_BANNER,
  formatCveStalenessCaveat,
  tierRank,
} from "@/pages/hardware-advisory-strings"

const FRAMEWORK_DISPLAY: Record<string, string> = {
  NIST_PQC: "NIST PQC Standards",
  NSM10: "NSM-10",
  CNSA2: "CNSA 2.0",
  ISO27001: "ISO 27001:2022",
  ETSI_QS: "ETSI Quantum-Safe",
  PCI_DSS: "PCI-DSS v4.0",
  CC: "Common Criteria",
  BSI_TR: "BSI TR-02102",
}
const FRAMEWORK_ORDER = ["NIST_PQC", "NSM10", "CNSA2", "ISO27001", "ETSI_QS", "PCI_DSS", "CC", "BSI_TR"]
const QRAMM_DIMS = ["CVI", "SGRM", "DPE", "ITR"] as const

// Static CSS string — pure constant, no user content interpolated.
//
// 213-06 D-14/T-213-11: the body,html rule below uses --print-bg/--print-fg,
// the two `--print-*` tokens 213-02 minted specifically for this rule (see
// 213-02-SUMMARY.md's `--print-bg` entry, which names this exact selector as
// its justification). Both tokens carry the IDENTICAL value in :root and
// .light by deliberate design (THEME_INVARIANT) — so unlike every other
// token in this file, `var(--print-bg)`/`var(--print-fg)` resolve correctly
// on `body`/`html` regardless of which class `<html>` actually carries in
// the PDF export's fresh, cookie-less, dark-defaulted Playwright context.
// This sidesteps the general "a descendant .light class cannot scope an
// ancestor rule" problem entirely for this one rule, because both sides of
// that cascade already agree on the same value by construction. Every other
// literal below IS scoped via the .quirk-print.light wrapper applied at each
// of the three return paths (loading/error/main) below.
const PRINT_CSS = [
  "body,html{background:var(--print-bg)!important;color:var(--print-fg)!important;font-family:Inter,-apple-system,sans-serif;font-size:14px}",
  ".print-section{break-before:page;padding-top:24px}",
  ".print-section:first-child{break-before:avoid}",
  "h1{font-size:28px;font-weight:600;margin-bottom:8px}",
  "h2{font-size:20px;font-weight:600;margin-bottom:12px;margin-top:24px}",
  "h3{font-size:16px;font-weight:600;margin-bottom:8px}",
  ".coverage-list{margin:8px 0 0 24px;padding:0;font-size:12px}",
  ".print-coverage{margin-top:16px}",
  "table{width:100%;border-collapse:collapse;font-size:12px}",
  "th{text-align:left;padding:6px 8px;border-bottom:2px solid var(--print-border);font-weight:600;background:var(--print-surface)}",
  "td{padding:5px 8px;border-bottom:1px solid var(--print-border);vertical-align:top}",
  ".badge{display:inline-block;padding:1px 6px;border-radius:4px;font-size:11px;font-weight:600}",
  ".sev-CRITICAL{background:var(--print-critical);color:var(--print-fg-inverse)}",
  ".sev-HIGH{background:var(--print-high);color:var(--print-fg-on-light)}",
  ".sev-MEDIUM{background:var(--print-medium);color:var(--print-fg-on-light)}",
  ".sev-LOW{background:var(--print-low);color:var(--print-fg-on-light)}",
  ".sev-INFO{background:var(--print-neutral);color:var(--print-fg-inverse)}",
  ".qs-Safe{background:var(--print-safe);color:var(--print-fg-on-light)}",
  ".qs-At-Risk{background:var(--print-medium);color:var(--print-fg-on-light)}",
  ".qs-Vulnerable{background:var(--print-critical);color:var(--print-fg-inverse)}",
  ".qs-Unknown{background:var(--print-neutral);color:var(--print-fg-inverse)}",
  ".meta{color:var(--print-muted);font-size:12px;margin-top:4px}",
  ".qramm-zero-note{margin-bottom:16px}",
  ".score-row{display:flex;gap:32px;flex-wrap:wrap;margin:16px 0}",
  ".score-item{text-align:center;min-width:80px}",
  ".score-number{font-size:28px;font-weight:600}",
  ".score-label{font-size:12px;font-weight:600;color:var(--print-muted)}",
  ".tier-scanner{background:var(--ds-accent);color:var(--print-fg-inverse)}",
  ".tier-self{background:transparent;color:var(--print-fg);border:1px solid var(--print-fg)}",
  ".tier-none{background:transparent;color:var(--print-muted);border:1px dashed var(--print-muted)}",
  ".qramm-radar{margin:16px 0}",
  ".qramm-footnote{font-size:12px;color:var(--print-muted);margin-top:8px;border-top:1px solid var(--print-border);padding-top:8px}",
  ".qramm-detail-section{margin-top:16px}",
  // Phase 259 D-08: Hardware PQC Advisory badges. Print tokens only (identical in
  // :root and .light), dark text on the light chips so every badge stays readable.
  ".hw-tier-1{background:var(--print-critical);color:var(--print-fg-inverse)}",
  ".hw-tier-2{background:var(--print-high);color:var(--print-fg-on-light)}",
  ".hw-tier-3{background:var(--print-low);color:var(--print-fg-on-light)}",
  ".hw-tier-na{background:var(--print-neutral);color:var(--print-fg-inverse)}",
  ".hw-cve,.hw-bridge-partial{background:var(--print-medium);color:var(--print-fg-on-light)}",
  ".hw-bridge-upstream{background:var(--print-low);color:var(--print-fg-on-light)}",
  ".hw-advisory table{font-size:11px}",
].join("")

function PrintFindings({ findings }: { findings: FindingItem[] }) {
  if (!findings.length) return <p className="meta">No findings recorded.</p>
  return (
    <table>
      <thead>
        <tr>
          <th>Severity</th><th>Host</th><th>Port</th><th>Title</th><th>Quantum Risk</th>
        </tr>
      </thead>
      <tbody>
        {findings.map((f, i) => (
          <tr key={i}>
            <td><span className={`badge sev-${f.severity}`}>{f.severity}</span></td>
            <td>{f.host}</td>
            <td>{f.port}</td>
            <td>{f.title}</td>
            <td>{f.quantum_risk ?? "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// Exported (not just module-private like PrintFindings/PrintCbom) so
// print-cert-disclosure.test.tsx can render the real component directly —
// Phase 194 DASH-09 D-13 cross-surface consistency guard.
export function PrintCerts({ certs, excludedCount }: { certs: CertItem[]; excludedCount: number }) {
  // Phase 194 DASH-09 / D-13 / D-14: disclosure + empty-state copy must stay
  // byte-identical to certificates.tsx — the cross-surface consistency guard.
  const disclosure = excludedCount > 0 && (
    <p className="meta">{excludedCount} TLS endpoints failed handshake and are not shown.</p>
  )
  if (!certs.length) {
    // D-13/D-14: disclosure-first ordering, byte-identical to
    // certificates.tsx (disclosure above the locked empty-state string).
    return (
      <>
        {disclosure}
        <p className="meta">No TLS certificates discovered in this scan.</p>
      </>
    )
  }
  return (
    <>
      {disclosure}
      <table>
      <thead>
        <tr>
          <th>Host</th><th>Port</th><th>Subject CN</th><th>Expiry</th><th>Algorithm</th><th>Quantum Safety</th>
        </tr>
      </thead>
      <tbody>
        {certs.map((c, i) => {
          const subjectCN = extractCN(c.cert_subject)
          // cert_not_after is date-only, not an instant (schemas.py Optional[str]; SCORE-03
          // Pitfall 1) — dispositioned out of this phase's backend fix, formatted in fixed UTC
          // via formatDateOnly so the calendar day cannot shift.
          const expiry = c.cert_not_after
            ? formatDateOnly(c.cert_not_after)
            : "—"
          const qsClass = c.quantum_safety ? `qs-${c.quantum_safety.replace(" ", "-")}` : ""
          return (
            <tr key={i}>
              <td>{c.host}</td>
              <td>{c.port}</td>
              <td style={{ fontFamily: "monospace", fontSize: 11 }}>{subjectCN}</td>
              <td>{expiry}</td>
              <td style={{ fontFamily: "monospace", fontSize: 11 }}>
                {c.cert_pubkey_alg ?? "—"}{c.cert_pubkey_size ? ` ${c.cert_pubkey_size}b` : ""}
              </td>
              <td>{c.quantum_safety ? <span className={`badge ${qsClass}`}>{c.quantum_safety}</span> : "—"}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
    </>
  )
}

function PrintCbom({ components }: { components: CbomComponent[] }) {
  if (!components.length) return <p className="meta">No CBOM data available.</p>
  return (
    <table>
      <thead>
        <tr>
          <th>Algorithm</th><th>Type</th><th>Key Size</th><th>Quantum Safety</th><th>Source Systems</th>
        </tr>
      </thead>
      <tbody>
        {components.map((c, i) => {
          const qsClass = c.quantum_safety ? `qs-${c.quantum_safety.replace(" ", "-")}` : ""
          return (
            <tr key={i}>
              <td style={{ fontFamily: "monospace", fontSize: 11 }}>{c.algorithm}</td>
              <td>{c.type ?? "—"}</td>
              <td>{c.key_size ? `${c.key_size} bits` : "—"}</td>
              <td>{c.quantum_safety ? <span className={`badge ${qsClass}`}>{c.quantum_safety}</span> : "—"}</td>
              <td style={{ fontSize: 11 }}>
                {c.source_systems.slice(0, 5).join(", ")}
                {c.source_systems.length > 5 ? ` +${c.source_systems.length - 5} more` : ""}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

// Exported so roadmap-score-lift.test.tsx can render it directly (mirrors
// PrintCerts' export convention for cross-surface consistency guards).
export function PrintRoadmap({
  nodes,
  projectedScore,
  notComputedReason,
  liftsNotComputedReason,
}: {
  nodes: RoadmapNode[]
  projectedScore?: number | null
  // Phase 278 D-32: evidence building failed, so no roadmap exists (not "nothing to do").
  notComputedReason?: string | null
  // Phase 278 D-32: scoring failed; the items stay but carry no lift.
  liftsNotComputedReason?: string | null
}) {
  if (notComputedReason) {
    return (
      <p className="meta">
        Migration roadmap not computed. {notComputedReason}
      </p>
    )
  }
  if (!nodes.length) return <p className="meta">No migration roadmap generated.</p>
  const grouped: Record<string, RoadmapNode[]> = {}
  for (const n of nodes) {
    const tf = n.timeframe ?? "Unknown"
    if (!grouped[tf]) grouped[tf] = []
    grouped[tf].push(n)
  }
  return (
    <div>
      {/* Phase 201 LIFT-05: projected line + advisory render before the
          grouped list, and only when projectedScore is not null — no
          placeholder paragraph in its absence. */}
      {liftsNotComputedReason && (
        <p className="meta">Score lifts not computed. {liftsNotComputedReason}</p>
      )}
      {projectedScore != null && (
        <p className="meta">
          Projected score if all items resolved: {formatScoreNumber(projectedScore)}
          <br />
          Advisory — this projection is a simulation and does not affect the readiness score.
        </p>
      )}
      {Object.entries(grouped).map(([tf, items]) => (
        <div key={tf} style={{ marginBottom: 16 }}>
          <h3>{tf}</h3>
          <ul style={{ paddingLeft: 20, margin: 0 }}>
            {items.map((n) => (
              <li key={n.id} style={{ marginBottom: 6 }}>
                <strong>{n.title}</strong>
                {/* Phase 201 LIFT-05: (+N pts) parenthetical after the title,
                    mirroring the `{n.why && ...}` conditional idiom. Absence
                    renders no parenthetical at all — never "(—)". */}
                {n.score_lift != null && n.score_lift > 0 && (
                  <span> (+{formatScoreNumber(n.score_lift)} pts)</span>
                )}
                {n.why && <span className="meta"> — {n.why}</span>}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

// Phase 259 D-08 / HWCVE-04: the Hardware PQC Advisory, mirroring the CLI report's
// quirk/reports/html_renderer.py render_hardware_section (canonical, 256 D-01). Strings
// come from hardware-advisory-strings.ts (parity-tested against the Python originals);
// label helpers from hardware-badge-labels.ts. React text nodes only.
const TIER_BADGE_CLASS: Record<string, string> = {
  "Tier 1": "hw-tier-1",
  "Tier 2": "hw-tier-2",
  "Tier 3": "hw-tier-3",
  "Tier N/A": "hw-tier-na",
}

function isAborted(state: string | null | undefined): boolean {
  return state != null && ABORTED_PROBE_STATES.includes(state)
}

function PrintHardwareCveCell({ f }: { f: HardwareFinding }) {
  // Distinguishable states, as the CLI's _cve_cell_html: not attempted (em dash),
  // attempted with no match or with the version not compared (259 review WR-05),
  // matched (count badge plus one NVD link per CVE).
  if (!f.cve_attempted) return <>—</>
  const matches = f.cve_matches ?? []
  if (!matches.length) return <span className="meta">{cveNoMatchText(f)}</span>
  return (
    <>
      <span className="badge hw-cve">
        {matches.length} CVEs ({f.cve_confidence ?? ""})
      </span>
      <br />
      <span>
        {matches.map((m, i) => (
          <span key={m.cve_id}>
            {i > 0 && ", "}
            <a href={m.source_url} target="_blank" rel="noopener noreferrer">{m.cve_id}</a>
          </span>
        ))}
      </span>
    </>
  )
}

export function PrintHardwareAdvisory({
  findings,
  cveSnapshotStale,
  cveLastVerified,
}: {
  findings: HardwareFinding[]
  cveSnapshotStale: boolean
  cveLastVerified: string | null
}) {
  // The CLI returns "" for no devices: no heading, no empty table.
  if (!findings.length) return null
  // Array.prototype.sort is stable, matching Python's sorted() for equal tiers.
  const rows = [...findings].sort((a, b) => tierRank(a.remediation_tier) - tierRank(b.remediation_tier))
  const anyUpstream = findings.some((f) => f.bridge_status === "upstream_mitigated")
  const anyAborted = findings.some((f) => isAborted(f.modbus_probe_state) || isAborted(f.bacnet_probe_state))
  const anyCveAttempted = findings.some((f) => f.cve_attempted)
  const anyPartial = findings.some((f) => f.is_partial_scan)
  return (
    <div className="print-section hw-advisory" data-testid="print-hardware-advisory">
      <h2>{HARDWARE_ADVISORY_HEADING}</h2>
      <p className="meta">{NOT_IN_SCORE_TEXT}</p>
      {/* Phase 159 D-159-N: the banner sits outside the advisory body, as in the CLI. */}
      {anyPartial && <p className="meta partial-scan-banner">{PARTIAL_SCAN_BANNER}</p>}
      <div data-testid="print-hardware-advisory-body">
        <p className="meta">
          {HARDWARE_ADVISORY_CAPTION}
          {anyUpstream && ` ${BRIDGE_CAVEAT}`}
        </p>
        {anyAborted && <p className="meta">{OTICS_ABORT_CAVEAT}</p>}
        {anyCveAttempted && <p className="meta">{CVE_SECTION_NOTE}</p>}
        {cveSnapshotStale && (
          <p className="meta">{formatCveStalenessCaveat(cveLastVerified ?? "unknown")}</p>
        )}
        <table>
          <thead>
            <tr>
              {HARDWARE_ADVISORY_COLUMNS.map((c) => <th key={c}>{c}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((f, i) => {
              const tier = f.remediation_tier || "Tier N/A"
              const bridge = bridgeLabel(f)
              return (
                <tr key={`${f.host}:${f.port}:${i}`}>
                  <td><span className={`badge ${TIER_BADGE_CLASS[tier] ?? "hw-tier-na"}`}>{tier}</span></td>
                  <td>{f.vendor}</td>
                  <td>{f.model || "Unknown"}</td>
                  <td style={{ fontFamily: "monospace", fontSize: 11 }}>{f.host}:{f.port}</td>
                  <td>{f.pqc_status}</td>
                  <td>{f.confidence}</td>
                  {/* Date-only ISO string, printed as the CLI prints it. */}
                  <td>{f.eol_date || "—"}</td>
                  <td>{f.remediation ?? ""}</td>
                  <td>{snmpLabel(f)}</td>
                  <td>{modbusLabel(f)}</td>
                  <td>{bacnetLabel(f)}</td>
                  <td>
                    {bridge ? (
                      <span
                        className={`badge ${f.bridge_status === "upstream_mitigated" ? "hw-bridge-upstream" : "hw-bridge-partial"}`}
                      >
                        {bridge}
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td><PrintHardwareCveCell f={f} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function PrintQRAMM({
  scoreResult,
  complianceRows,
  scoreStale = false,
  overallState,
}: {
  scoreResult: QRAMMScoreResponse | null
  complianceRows: QRAMMComplianceMapRow[] | null
  scoreStale?: boolean
  // Phase 234 review IN-03: the server's SessionRead.score_overall_state.
  overallState?: OverallDisplayState | null
}) {
  if (!scoreResult || !complianceRows) {
    return (
      <p className="meta">
        No QRAMM assessment completed — run an assessment from the dashboard to populate this section.
      </p>
    )
  }

  // Radar polygon points (compass: CVI=top, SGRM=right, DPE=bottom, ITR=left)
  const cx = 100, cy = 100, r = 80
  const cviScore  = scoreResult.dimensions["CVI"]?.score  ?? 0
  const sgrmScore = scoreResult.dimensions["SGRM"]?.score ?? 0
  const dpeScore  = scoreResult.dimensions["DPE"]?.score  ?? 0
  const itrScore  = scoreResult.dimensions["ITR"]?.score  ?? 0
  const cviPt  = [cx,                 cy - (cviScore  / 4) * r] as const
  const sgrmPt = [cx + (sgrmScore / 4) * r, cy] as const
  const dpePt  = [cx,                 cy + (dpeScore  / 4) * r] as const
  const itrPt  = [cx - (itrScore  / 4) * r, cy] as const
  const polygon = [cviPt, sgrmPt, dpePt, itrPt].map(([x, y]) => `${x},${y}`).join(" ")

  // Phase 231 D-21b, Phase 279 D-12: a dimension's state comes from ALL its rows' coverage_status
  // (rows of one dimension can differ, an unanswered practice area reads pending beside answered
  // ones); a dimension with no rows at all is Not assessed.
  const dimensionState: Record<string, AssessmentState> = {}
  for (const d of QRAMM_DIMS) {
    dimensionState[d] = dimensionStateFromRows(complianceRows, d)
  }

  // Phase 279 D-22/D-25: why a dimension score reads 0, from the same rows.
  const unansweredSentence = unansweredAreasSentence(unansweredAreasFromRows(complianceRows))

  const naCvi = dimensionState["CVI"] === "not-assessed"
  const naSgrm = dimensionState["SGRM"] === "not-assessed"
  const naDpe = dimensionState["DPE"] === "not-assessed"
  const naItr = dimensionState["ITR"] === "not-assessed"

  // Phase 231 D-06a: per-framework composition — practice-area rows counted by assessment state.
  const frameworkCounts: Record<string, Record<AssessmentState, number>> = {}
  for (const fw of FRAMEWORK_ORDER) {
    const counts: Record<AssessmentState, number> = { "scanner-measured": 0, "self-assessed": 0, "not-assessed": 0, stale: 0 }
    for (const row of complianceRows) {
      if (row.framework === fw) counts[stateFromCoverageStatus(row.coverage_status)] += 1
    }
    frameworkCounts[fw] = counts
  }
  const COUNT_STATES: AssessmentState[] = ["scanner-measured", "self-assessed", "not-assessed", "stale"]

  // Phase 234 D-14/D-23/D-25/D-27: the overall over assessed dimensions with "N of 4"; a legacy
  // score (no answered_by_dimension) reads Recalculate and a stale one reads Stale, never a
  // maturity level. The server's state is authoritative (IN-03); the TS twin derives it only when
  // the session detail carries none.
  const state = overallState ?? overallDisplayState(scoreResult, scoreStale)
  const suppressed = suppressedOverallLabel(state)
  let overallText: string
  if (suppressed != null) {
    overallText = suppressed
  } else if (typeof scoreResult.dimensions_assessed === "number") {
    const overall = typeof scoreResult.overall === "number" ? scoreResult.overall.toFixed(2) : "—"
    overallText = `${overallMaturityLabel(scoreResult.overall)} (${overall}) — ${dimensionsAssessedLabel(
      scoreResult.dimensions_assessed,
      scoreResult.dimensions_total ?? QRAMM_DIMS.length,
    )}`
  } else {
    overallText = overallMaturityLabel(scoreResult.overall)
  }

  // Group compliance rows by framework
  const grouped: Record<string, QRAMMComplianceMapRow[]> = {}
  for (const row of complianceRows) {
    if (!grouped[row.framework]) grouped[row.framework] = []
    grouped[row.framework].push(row)
  }

  return (
    <div>
      {/* Layout order per UI-SPEC §Layout Structure: radar SVG FIRST, then executive intro paragraph. */}
      <div style={{ width: 200, height: 240, margin: "16px 0" }}>
        <svg viewBox="0 -20 200 240" width={200} height={240} className="qramm-radar">
          {/* Axis lines */}
          <line x1={100} y1={100} x2={100} y2={20}  stroke="var(--print-border)" strokeWidth={1} />
          <line x1={100} y1={100} x2={180} y2={100} stroke="var(--print-border)" strokeWidth={1} />
          <line x1={100} y1={100} x2={100} y2={180} stroke="var(--print-border)" strokeWidth={1} />
          <line x1={100} y1={100} x2={20}  y2={100} stroke="var(--print-border)" strokeWidth={1} />
          {/* Score polygon */}
          <polygon
            points={polygon}
            fill="var(--ds-accent)"
            fillOpacity={0.18}
            stroke="var(--ds-accent)"
            strokeWidth={2}
          />
          {/* Axis labels — D-18 IN-04 / U-09: a not-assessed dimension adds a second line. */}
          <text x={100} y={naCvi ? -2 : 14} textAnchor="middle" fontSize={12} fill="var(--print-muted)">
            <tspan x={100}>CVI</tspan>
            {naCvi && <tspan x={100} dy={16}>(not assessed)</tspan>}
          </text>
          <text x={194} y={104} textAnchor="end" fontSize={12} fill="var(--print-muted)">
            <tspan x={194}>SGRM</tspan>
            {naSgrm && <tspan x={194} dy={16}>(not assessed)</tspan>}
          </text>
          <text x={100} y={196} textAnchor="middle" fontSize={12} fill="var(--print-muted)">
            <tspan x={100}>DPE</tspan>
            {naDpe && <tspan x={100} dy={16}>(not assessed)</tspan>}
          </text>
          <text x={6} y={104} textAnchor="start" fontSize={12} fill="var(--print-muted)">
            <tspan x={6}>ITR</tspan>
            {naItr && <tspan x={6} dy={16}>(not assessed)</tspan>}
          </text>
          {/* Score values adjacent to each polygon vertex */}
          <text x={cviPt[0] + 4}  y={cviPt[1] - 4}  fontSize={12} fontWeight={600} fill="var(--print-fg)">{cviScore.toFixed(1)}</text>
          <text x={sgrmPt[0] - 4} y={sgrmPt[1] - 4} fontSize={12} fontWeight={600} fill="var(--print-fg)" textAnchor="end">{sgrmScore.toFixed(1)}</text>
          <text x={dpePt[0] + 4}  y={dpePt[1] + 12} fontSize={12} fontWeight={600} fill="var(--print-fg)">{dpeScore.toFixed(1)}</text>
          <text x={itrPt[0] + 4}  y={itrPt[1] - 4}  fontSize={12} fontWeight={600} fill="var(--print-fg)">{itrScore.toFixed(1)}</text>
        </svg>
      </div>

      <p>
        This section summarizes the organization's QRAMM (Quantum Readiness &amp; Maturity Model) governance posture based on the most recent completed assessment.
      </p>

      <h3>Dimension Scorecard</h3>
      <table>
        <thead>
          <tr><th>Dimension</th><th>Assessment</th><th>Raw Score</th><th>Weighted Score</th></tr>
        </thead>
        <tbody>
          {QRAMM_DIMS.map((d) => {
            const dim = scoreResult.dimensions[d]
            const raw = dim?.score ?? 0
            const weighted = dim?.weighted ?? 0
            const state = dimensionState[d]
            // D-15: a stale dimension's saved score no longer describes its answers.
            const assessed = state === "scanner-measured" || state === "self-assessed"
            return (
              <tr key={d}>
                <td>{d}</td>
                <td><span className={`badge ${ASSESSMENT_PRINT_CLASS[state]}`}>{ASSESSMENT_LABEL[state]}</span></td>
                <td>{assessed ? raw.toFixed(1) : "—"}</td>
                <td>{assessed ? weighted.toFixed(2) : "—"}</td>
              </tr>
            )
          })}
          <tr>
            <td colSpan={4} style={{ fontWeight: 600, textAlign: "right" }}>
              Overall maturity: {overallText}
            </td>
          </tr>
        </tbody>
      </table>
      {unansweredSentence != null && (
        <p className="meta qramm-zero-note" data-testid="qramm-unanswered-areas">{unansweredSentence}</p>
      )}
      {scoreStale && (
        <p className="meta" data-testid="qramm-print-score-stale">
          {ASSESSMENT_LABEL.stale}: answers changed after this score was saved.
        </p>
      )}

      <h3>Compliance Framework Coverage</h3>
      <p className="meta">Counts are practice areas per framework, grouped by how each was assessed. Areas not assessed are only in the &quot;Not assessed&quot; count.</p>
      <table>
        <thead>
          <tr>
            <th>Framework</th>
            {COUNT_STATES.map((st) => <th key={st}>{ASSESSMENT_LABEL[st]}</th>)}
          </tr>
        </thead>
        <tbody>
          {FRAMEWORK_ORDER.map((fw) => (
            <tr key={fw}>
              <td>{FRAMEWORK_DISPLAY[fw]}</td>
              {COUNT_STATES.map((st) => <td key={st}>{frameworkCounts[fw][st]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="qramm-footnote">{QRAMM_COVERAGE_SENTENCE}</p>

      {FRAMEWORK_ORDER.map((fw) => {
        const rows = grouped[fw] ?? []
        return (
          <div key={fw} className="qramm-detail-section">
            <h3>{FRAMEWORK_DISPLAY[fw]}</h3>
            <table>
              <thead>
                <tr>
                  <th>Practice Area</th>
                  <th>Dimension</th>
                  <th>Relevance Score</th>
                  <th>Assessment</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const state = stateFromCoverageStatus(row.coverage_status)
                  return (
                    <tr key={row.practice_number}>
                      <td style={{ fontFamily: "monospace", fontSize: 11 }}>{row.practice_area}</td>
                      <td>{row.dimension}</td>
                      <td>{row.relevance_score === null ? "—" : row.relevance_score.toFixed(2)}</td>
                      <td><span className={`badge ${ASSESSMENT_PRINT_CLASS[state]}`}>{ASSESSMENT_LABEL[state]}</span></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )
      })}
    </div>
  )
}

export function PrintPage() {
  // 261120: Export PDF opens /print?scan_id=... in a fresh browser with no dashboard
  // state; read it once so the first fetch already targets the selected scan.
  const [urlScanId] = useState(() => new URLSearchParams(window.location.search).get("scan_id"))
  // Phase 268 D-03: the export route pins the scan it expects ("Latest" exports); read once.
  const [expectScanId] = useState(() => new URLSearchParams(window.location.search).get("expect"))
  const { data, loading, error, errorStatus } = useScanData(urlScanId)
  const {
    scoreResult,
    complianceRows,
    scoreStale,
    scoreOverallState,
    loading: qrammLoading,
    error: qrammError,
  } = useQRAMMPrintData()

  // BR-05 (D-06): clear stale data-ready on mount (in case a previous PrintPage left it set)
  // and on unmount, so the attribute does not survive client-side navigation.
  // Empty dep array — runs once on mount, cleanup on unmount only.
  useEffect(() => {
    document.body.removeAttribute('data-ready')
    document.body.removeAttribute('data-error-status')
    return () => {
      document.body.removeAttribute('data-ready')
      document.body.removeAttribute('data-error-status')
    }
  }, [])

  // Phase 268 D-03: the scan that loaded is not the one the export asked for.
  const mismatch = !!(expectScanId && data && data.meta.scan_id !== expectScanId)

  // QRAMM hook errors should not block the rest of the PDF — log and render the no-session fallback in that section.
  if (qrammError) {
    console.error("QRAMM print data error:", qrammError)
  }

  // Set data-ready only when both hooks have resolved. No cleanup return: removing the
  // attribute on every dependency change creates a transient window that PDF renderers
  // polling the attribute could observe before the re-set fires.
  // Phase 268 D-06: this single effect owns data-ready, in the order
  // error -> expect mismatch -> ready, so the route can map a terminal failure
  // (data-error-status) instead of timing out into DASHBOARD-012.
  useEffect(() => {
    if (error) {
      document.body.setAttribute('data-ready', 'error')
      document.body.setAttribute('data-error-status', String(errorStatus ?? 0))
    } else if (mismatch) {
      document.body.setAttribute('data-ready', 'error')
      document.body.setAttribute('data-error-status', '409')
    } else if (data && !loading && !qrammLoading && !qrammError) {
      // D-03 (WR-07): also gate on !qrammError so the PDF renderer never
      // captures a page that is missing the Q section due to a QRAMM hook error.
      document.body.setAttribute('data-ready', 'true')
    }
  }, [data, loading, error, errorStatus, mismatch, qrammLoading, qrammError])

  // T-213-11 (213-06): every return path is rooted in an element carrying
  // both `light` (pins descendant var(--token) reads to the .light block's
  // values regardless of the ambient <html> class the PDF export's fresh
  // Playwright context defaults to) and `quirk-print` (a stable hook class
  // for PRINT_CSS selectors). The error path's literal "red" is the reason
  // this wrapper cannot be applied to the main content div alone — see
  // print-light-scope.test.tsx for the rendered proof.
  if (loading) {
    return (
      <div className="light quirk-print" style={{ padding: 40, fontFamily: "sans-serif" }}>
        Loading scan data...
      </div>
    )
  }
  if (error) {
    return (
      <div className="light quirk-print" style={{ padding: 40, fontFamily: "sans-serif", color: "var(--print-critical)" }}>
        {error}
      </div>
    )
  }
  if (mismatch) {
    return (
      <div className="light quirk-print" style={{ padding: 40, fontFamily: "sans-serif", color: "var(--print-critical)" }}>
        The latest scan changed after this page loaded, so this report would not match the screen. Reload the dashboard and export again.
      </div>
    )
  }
  if (!data) return null

  const { meta, score, confidence, findings, certificates, cbom_components, roadmap, coverage } = data
  const coveragePhases = coverage && coverage.recorded ? coverage.phases : []
  // Phase 268 D-14: one counting rule (lib/coverage-reason.ts); disabled phases never show the section.
  const { show: showScanCoverage, headline: coverageHeadlineText } = coverageHeadline(coveragePhases)
  const actionablePhases = coveragePhases.filter((p) => p.status !== "ran" && p.reason !== "disabled-by-config")
  const disabledPhases = coveragePhases.filter((p) => p.status !== "ran" && p.reason === "disabled-by-config")
  // D-13: /print is a client deliverable and must not depend on which laptop rendered it — the
  // four Python renderers already emit "%Y-%m-%d %H:%M UTC" (quirk/reports/executive.py,
  // technical.py), so this fixes the zone to UTC and adds the label rather than following the
  // browser's ambient zone the interactive dashboard uses.
  const scanDate = meta.scanned_at
    ? formatScanDateTime(meta.scanned_at, { timeZone: "UTC" })
    : "Unknown"

  return (
    // D-28 (IN-06): inject static print CSS via JSX <style>. The CSS string
    // is a pure module-level constant — no user content is interpolated.
    <>
      <style>{PRINT_CSS}</style>
      <div className="light quirk-print" style={{ padding: "0 24px", maxWidth: 900, margin: "0 auto" }}>

        {/* D-03 (WR-07): visible alert when QRAMM data could not be loaded. */}
        {qrammError && (
          <div role="alert" className="text-destructive text-sm" style={{ padding: "8px 0" }}>
            QRAMM data unavailable — Q section omitted
          </div>
        )}

        {/* Section 1: Cover */}
        <div className="print-section">
          <h1>QU.I.R.K. — Scan Results</h1>
          <p className="meta">Scan date: {scanDate}</p>
          <p className="meta">
            {meta.total_endpoints} endpoint(s) scanned &nbsp;·&nbsp; {meta.total_findings} finding(s)
          </p>
        </div>

        {/* Section 2: Executive Summary */}
        <div className="print-section">
          <h2>Executive Summary</h2>
          {/* SCORE-06 honest-absence: an unassessed subscore renders as an em-dash,
              never as a zero and never as NOTHING. These seven sites rendered the
              raw value, so a null printed as empty space under its label — which
              reads as a broken report rather than as "we did not assess this".
              `docs/report-interpretation.md` documents the em-dash convention and
              `executive.tsx`'s SubscoreSlot already implements it; print.tsx was
              the outlier. Observed live on a real 370-endpoint scan, where
              `data_in_motion` printed as a bare label with no number above it.
              999.115 makes this MORE visible, not less: excluding unassessed
              domains from the headline is exactly what produces the nulls. */}
          <div className="score-row">
            <div className="score-item">
              {/* Phase 278 D-16/D-17: a server failure prints "Not computed" and the
                  API's reason, never a dash that could pass for an unassessed score
                  and never "(null)". */}
              <div className="score-number">
                {score.not_computed_reason ? "Not computed" : (score.score ?? "—")}
              </div>
              <div className="score-label">
                Overall Readiness{score.rating && !score.not_computed_reason ? ` (${score.rating})` : ""}
              </div>
              {score.not_computed_reason && (
                <div className="score-cap-reason">{score.not_computed_reason}</div>
              )}
              {/* SCORE-04 / D-09/D-10 (184.4): band-cap reason, shown when the
                  band was capped by an open CRITICAL finding (BAND severity floor). */}
              {score.rating_cap_reason && (
                <div className="score-cap-reason">{score.rating_cap_reason}</div>
              )}
              {/* Phase 258 D-03: the API's calibration note verbatim, else the profile. */}
              <div>
                <CalibrationNote
                  profile={score.calibration_profile}
                  recorded={score.calibration_recorded}
                  note={score.calibration_note}
                />
              </div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.hygiene ?? "—"}</div>
              <div className="score-label">Hygiene</div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.modern_tls ?? "—"}</div>
              <div className="score-label">Modern TLS</div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.identity_trust ?? "—"}</div>
              <div className="score-label">Identity</div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.agility_signals ?? "—"}</div>
              <div className="score-label">Agility</div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.data_at_rest ?? "—"}</div>
              <div className="score-label">Data at Rest</div>
            </div>
            <div className="score-item">
              <div className="score-number">{score.subscores.data_in_motion ?? "—"}</div>
              <div className="score-label">Data in Motion</div>
            </div>
          </div>
          <p className="meta">
            {confidence.confidence_score === null
              ? "Confidence: not computed"
              : `Confidence: ${confidence.confidence_rating} (${confidence.confidence_score}%)`}
          </p>
          {showScanCoverage && coverage && (
            <div className="print-coverage" data-testid="print-scan-coverage">
              <h3>Scan Coverage</h3>
              <p>
                <strong>
                  {coverageHeadlineText}
                </strong>
              </p>
              <p className="meta">
                Some scan phases did not run or did not finish. Findings and scores in this report cover only the phases that ran.
              </p>
              {actionablePhases.length > 0 && (
                <ul className="coverage-list">
                  {actionablePhases.map((p) => (
                    <li key={p.phase_name}>{phaseRecordText(p)}</li>
                  ))}
                </ul>
              )}
              {disabledPhases.length > 0 && (
                <p className="meta">
                  Not enabled in this scan's configuration: {disabledPhases.map((p) => p.label).join(", ")}.
                </p>
              )}
            </div>
          )}
        </div>

        {/* Section 3: Findings */}
        <div className="print-section">
          <h2>Findings</h2>
          <PrintFindings findings={findings} />
        </div>

        {/* Section 4: Certificate Inventory */}
        <div className="print-section">
          <h2>Certificate Inventory</h2>
          <PrintCerts certs={certificates} excludedCount={data.excluded_cert_count} />
        </div>

        {/* Section 5: CBOM */}
        <div className="print-section">
          <h2>Cryptographic Bill of Materials</h2>
          <PrintCbom components={cbom_components} />
        </div>

        {/* Section 6: Migration Roadmap (text list — no Cytoscape graph in print per UI-SPEC) */}
        <div className="print-section">
          <h2>Migration Roadmap</h2>
          <PrintRoadmap
            nodes={roadmap.nodes}
            projectedScore={data.projected_score ?? null}
            notComputedReason={roadmap.not_computed_reason ?? null}
            liftsNotComputedReason={score.not_computed_reason ?? null}
          />
        </div>

        {/* Section 6b (Phase 259 D-08): Hardware PQC Advisory, absent with no hardware findings.
            Built from the same /api/scan/latest payload: no new fetch, data-ready unchanged. */}
        <PrintHardwareAdvisory
          findings={data.hardware_findings ?? []}
          cveSnapshotStale={data.cve_snapshot_stale === true}
          cveLastVerified={data.cve_last_verified ?? null}
        />

        {/* Section 7: QRAMM Governance Assessment */}
        <div className="print-section">
          <h2>QRAMM Governance Assessment</h2>
          <PrintQRAMM
            scoreResult={qrammError ? null : scoreResult}
            complianceRows={qrammError ? null : complianceRows}
            scoreStale={scoreStale === true}
            overallState={scoreOverallState ?? null}
          />
        </div>

        {/* Phase 222 D-18: end-of-document colophon with the fixed Ink logo */}
        <div className="print-colophon" style={{ marginTop: "24px", fontSize: "12px" }}>
          Generated by{" "}
          <img
            src={quirkLogoUrl}
            alt="QU.I.R.K."
            height={24}
            style={{ verticalAlign: "middle" }}
          />{" "}
          Quantum Infrastructure Readiness Kit
        </div>

      </div>
    </>
  )
}
