import { useScanData } from "@/hooks/useScanData"
import { useSelectedScan } from "@/hooks/useSelectedScan"
import { formatInstantDate } from "@/lib/datetime"
import { fetchApi } from "@/lib/api"
import { COVERAGE_SKIP_ADVISORY_CATEGORIES, humanSkipCategory } from "@/lib/coverage-reason"
import { ScoreGauge } from "@/components/gauges/ScoreGauge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { PageSpinner } from "@/components/PageSpinner"
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts"
import { Button } from "@/components/ui/button"
import {
  Tooltip as UiTooltip,
  TooltipContent as UiTooltipContent,
  TooltipProvider as UiTooltipProvider,
  TooltipTrigger as UiTooltipTrigger,
} from "@/components/ui/tooltip"
import { Download, Loader2, AlertTriangle } from "lucide-react"
import { Link } from "react-router-dom"
import { useEffect, useRef, useState } from "react"
import {
  REPORT_FORMATS,
  reportsBase,
  useReportBlobDownloads,
  type ReportFormatAvailability,
  type ReportFormatKey,
  type ReportManifest,
} from "@/lib/report-downloads"
import { useMergeLatest } from "@/hooks/useMergeLatest"
import { RegressionAlertChip } from "@/components/RegressionAlertChip"
import { ExecutiveVerdict } from "@/components/ExecutiveVerdict"
import { CalibrationNote } from "@/components/CalibrationNote"
import { coerceErrorDetail } from "./executive-utils"
import type { PartialFailureEntry } from "@/types/api"
import { useVertical } from "@/context/vertical-context"
// 188 review WR-05: the not-computed statement is composed ONCE
// (quirk/reports/content_model.py::NOT_COMPUTED_STATEMENT) and delivered via
// this generated, freshness-gated artifact — never hardcode a second copy of
// the sentence in this file (tests/test_score_strings_freshness.py gates it).
import scoreStrings from "@/lib/score-strings.json"

const SEVERITY_COLORS: Record<string, string> = {
  CRITICAL: "hsl(var(--status-critical))",
  // HIGH pairs with --risk-badge-high-foreground (220 22% 12%) in index.css (D-09). No text is
  // currently rendered on top of this Recharts <Cell> fill — it is a solid bar-fill color with no
  // overlaid label — so the foreground half of the token pair has no consuming site in this file.
  // See 165-04-SUMMARY.md.
  HIGH: "hsl(var(--risk-badge-high))",
  MEDIUM: "hsl(var(--status-warning))",
  LOW: "hsl(var(--chart-tls))",
  INFO: "hsl(var(--status-neutral))",
}

// Phase 251 D-07: formats, manifest types, URL base and the blob download live in
// lib/report-downloads.ts (shared with Scan History).
const SCAN_NOT_FOUND_REASON = "No report files were found for this scan on the server."
const FETCH_FAILED_REASON = "The report list could not be loaded."

// A manifest with every format unavailable for one honest reason. Used only
// for the 404-for-the-selected-scan state; a fetch FAILURE is its own state
// (251 UI-2) and never borrows this "no scan yet" shape.
function unavailableManifest(reason: string): ReportManifest {
  return {
    scan_time: null,
    stamp: null,
    formats: REPORT_FORMATS.reduce((acc, f) => {
      acc[f.key] = { available: false, reason }
      return acc
    }, {} as Record<ReportFormatKey, ReportFormatAvailability>),
  }
}

// Manifest result keyed by the scan id it was fetched for, so "loading" is
// derived (result id !== selected id) instead of set synchronously in an effect.
interface ManifestResult {
  forScanId: string | null
  // 251 review IN-05: the reload generation it was fetched for, so an
  // in-place retry for the same scan reads as loading too.
  forReload: number
  manifest: ReportManifest | null
  failed: boolean
}

function allFormatsUnavailable(manifest: ReportManifest | null): boolean {
  if (!manifest) return true
  return REPORT_FORMATS.every((f) => !manifest.formats[f.key]?.available)
}

const CONFIDENCE_BADGE_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  HIGH: "default",
  MEDIUM: "secondary",
  LOW: "outline",
  VERY_LOW: "destructive",
  NO_DATA: "outline",
}

// Phase 188 SCORE-06 / 188-04 Task 2: an unassessed subscore renders as an
// em-dash placeholder tile, visibly distinct from a genuine 0/25 gauge —
// never a fabricated 0 (T-188-13). Matches ScoreGauge's own layout footprint
// so the gauges row does not reflow when a category is unassessed.
function SubscoreSlot({ score, label, maxValue = 25 }: { score: number | null; label: string; maxValue?: number }) {
  if (score === null) {
    return (
      <div className="flex flex-col items-center gap-2">
        <div
          className="flex items-center justify-center text-muted-foreground"
          style={{ width: 120, height: 120 / 2 + 20 }}
        >
          <span style={{ fontSize: 20, fontWeight: 600 }}>—</span>
        </div>
        <span
          className="text-muted-foreground"
          style={{ fontSize: 12, fontWeight: 600, textAlign: "center" }}
        >
          {label}
        </span>
      </div>
    )
  }
  return <ScoreGauge score={score} label={label} size={120} maxValue={maxValue} />
}

export function ScannerStatusCard({ failures }: { failures: PartialFailureEntry[] }) {
  function badgeElement(entry: PartialFailureEntry) {
    const cat = entry.error_category
    // Derive status from error_category per UI-SPEC:
    // COVERAGE_SKIP_ADVISORY_CATEGORIES (235.3 D-07) -> Skipped (gray), exception -> Failed (red), partial -> Partial (amber)
    if (COVERAGE_SKIP_ADVISORY_CATEGORIES.includes(cat)) {
      return (
        <Badge variant="secondary" aria-label="status: Skipped">
          Skipped
        </Badge>
      )
    }
    if (cat === "exception") {
      return (
        <Badge variant="destructive" aria-label="status: Failed">
          Failed
        </Badge>
      )
    }
    // partial or unknown -> amber custom badge
    return (
      <Badge
        className="bg-[var(--ds-high-dim)] text-[var(--ds-high)] border border-[var(--ds-high-bdr)]"
        aria-label="status: Partial"
      >
        Partial
      </Badge>
    )
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle style={{ fontSize: 20, fontWeight: 600 }}>
          Scanner Status
        </CardTitle>
      </CardHeader>
      <CardContent>
        {failures.map((entry, idx) => (
          <div
            key={idx}
            className="flex items-center gap-3 py-2 border-b border-border last:border-0"
          >
            <span className="text-muted-foreground text-sm w-24 shrink-0">
              {entry.stage}
            </span>
            <span className="text-sm w-32 shrink-0">{entry.scanner}</span>
            {badgeElement(entry)}
            <span
              className="text-muted-foreground text-sm w-28 shrink-0 whitespace-normal break-words"
              title={entry.error_category}
            >
              {humanSkipCategory(entry.error_category)}
            </span>
            <span
              className="text-sm truncate max-w-[60ch]"
              title={entry.error_message}
            >
              {entry.error_message}
            </span>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}

export function ExecutivePage() {
  const { data, loading, error } = useScanData()
  const { selectedScanId } = useSelectedScan()
  const { merge } = useMergeLatest()
  const vertical = useVertical()
  const [pdfExporting, setPdfExporting] = useState(false)
  const [pdfMessage, setPdfMessage] = useState<{ text: string; tone: "status" | "error" } | null>(null)

  // Phase 209 DELIV-02: report-download control state. Per-format loading is
  // a Set (not a single nullable string) — the concurrency leg requires two
  // simultaneous in-flight downloads to be independently observable.
  const [manifestResult, setManifestResult] = useState<ManifestResult | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const { downloading: downloadingFormats, message: downloadMessage, download } = useReportBlobDownloads(reportsBase(selectedScanId))
  const manifestLoading =
    !manifestResult || manifestResult.forScanId !== selectedScanId || manifestResult.forReload !== reloadKey
  const manifest = manifestLoading ? null : manifestResult.manifest
  const manifestFailed = !manifestLoading && manifestResult.failed
  const loadingRef = useRef<HTMLSpanElement | null>(null)
  const focusInGroupRef = useRef(false)
  const retryRef = useRef<HTMLButtonElement | null>(null)
  const captionRef = useRef<HTMLSpanElement | null>(null)
  const retryingRef = useRef(false)

  // D-06 (WR-05): track revoke timer + blob URL in refs so a useEffect
  // cleanup releases both on unmount. Prevents the setTimeout from firing
  // after the component is gone and prevents blob URL leaks when the user
  // navigates away mid-download.
  const revokeTimerRef = useRef<number | null>(null)
  const blobUrlRef = useRef<string | null>(null)

  useEffect(() => {
    return () => {
      if (revokeTimerRef.current !== null) {
        clearTimeout(revokeTimerRef.current)
        revokeTimerRef.current = null
      }
      if (blobUrlRef.current) {
        URL.revokeObjectURL(blobUrlRef.current)
        blobUrlRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadManifest() {
      let result: ManifestResult = { forScanId: selectedScanId, forReload: reloadKey, manifest: null, failed: true }
      try {
        const resp = await fetchApi(`${reportsBase(selectedScanId)}/manifest`)
        if (resp.ok) {
          const body = (await resp.json()) as ReportManifest
          // A body without a formats map is a malformed response, not "no reports".
          if (body && typeof body === "object" && body.formats) {
            result = { forScanId: selectedScanId, forReload: reloadKey, manifest: body, failed: false }
          }
        } else if (resp.status === 404 && selectedScanId) {
          result = {
            forScanId: selectedScanId,
            forReload: reloadKey,
            manifest: unavailableManifest(SCAN_NOT_FOUND_REASON),
            failed: false,
          }
        }
      } catch {
        // stays failed: a fetch failure is not "no scan yet"
      }
      if (!cancelled) setManifestResult(result)
    }
    loadManifest()
    return () => {
      cancelled = true
    }
  }, [selectedScanId, reloadKey])

  // IN-05 focus rule (mirrors ReportsDialog's Reload Report List): the retry
  // button unmounts while the manifest reloads, so focus moves to the loading
  // status, then to the result caption on success or back to the retry button
  // on failure. Never left on a removed node.
  useEffect(() => {
    if (!retryingRef.current) return
    if (manifestLoading) {
      loadingRef.current?.focus()
      return
    }
    retryingRef.current = false
    if (manifestFailed) retryRef.current?.focus()
    else captionRef.current?.focus()
  }, [manifestLoading, manifestFailed])

  function handleRetryManifest() {
    retryingRef.current = true
    setReloadKey((k) => k + 1)
  }

  // UI-2 focus rule: a focused download button unmounts while the manifest for a
  // newly selected scan loads; hand focus to the loading span so it never falls
  // to <body>. Only when focus was inside the download group.
  useEffect(() => {
    if (manifestLoading && focusInGroupRef.current && document.activeElement === document.body) {
      loadingRef.current?.focus()
    }
    if (manifestLoading) focusInGroupRef.current = false
  }, [manifestLoading])

  function handleDownloadFormat(fmt: ReportFormatKey, extension: string) {
    return download(reportsBase(selectedScanId), fmt, extension, manifest?.stamp)
  }

  async function handleExportPdf() {
    setPdfExporting(true)
    setPdfMessage({ text: "Generating PDF...", tone: "status" })
    try {
      // 261120: the server renders /print in its own browser, so name the selected scan.
      // Phase 268 D-02: with no selection, pin the scan on screen by its run key, or ask the
      // server to check that the latest scan is still the one shown. The final {} is only
      // reachable before data has loaded, when the Export button is not rendered.
      const exportBodyJson = selectedScanId
        ? { scan_id: selectedScanId }
        : data?.meta.scan_run_id
          ? { scan_id: data.meta.scan_run_id }
          : data
            ? { expected_scan_id: data.meta.scan_id }
            : {}
      const resp = await fetchApi("/api/export/pdf", {
        method: "POST",
        body: JSON.stringify(exportBodyJson),
      })
      if (resp.ok) {
        const blob = await resp.blob()
        const url = URL.createObjectURL(blob)
        const a = document.createElement("a")
        const date = new Date().toISOString().split("T")[0]
        a.href = url
        a.download = `quirk-report-${date}.pdf`
        document.body.appendChild(a)
        a.click()
        document.body.removeChild(a)
        // D-06 (WR-05): Revoke after a tick so the browser has time to
        // start the fetch. Track both the timer id and the blob URL so the
        // component-scope cleanup effect can release them on unmount.
        blobUrlRef.current = url
        revokeTimerRef.current = window.setTimeout(() => {
          URL.revokeObjectURL(url)
          blobUrlRef.current = null
          revokeTimerRef.current = null
        }, 100)
        setPdfMessage({ text: `PDF saved to ~/Downloads/quirk-report-${date}.pdf`, tone: "status" })
      } else {
        const body = await resp.json().catch(() => null)
        const detail = coerceErrorDetail(body)
        // Phase 268 D-05: a string detail is always shown verbatim; otherwise say what the
        // status means. The Playwright hint is only true for a 503 (browser unavailable).
        const looksUseful =
          body && typeof body === "object" && typeof (body as {detail?: unknown}).detail === 'string'
        let text: string
        if (looksUseful) {
          text = detail
        } else if ([400, 404, 409, 422].includes(resp.status)) {
          text = "The selected scan could not be exported. Reload the page, then export again."
        } else if (resp.status === 503) {
          text = "PDF export failed. Ensure Playwright is installed: playwright install chromium"
        } else {
          text = "PDF export failed on the server. Check the server log, then export again."
        }
        setPdfMessage({ text, tone: "error" })
      }
    } catch {
      setPdfMessage({
        text: "PDF export failed: the dashboard server could not be reached. Check that it is running, then export again.",
        tone: "error",
      })
    } finally {
      setPdfExporting(false)
    }
  }

  if (loading) return <PageSpinner ariaLabel="Loading executive summary" />

  if (error) {
    return (
      <div className="text-center py-12">
        <p className="text-muted-foreground">{error}</p>
      </div>
    )
  }

  if (!data || !data.score) {
    return (
      <div className="space-y-4 py-8">
        <h1 style={{ fontSize: 20, fontWeight: 600 }}>Executive Summary</h1>
        <p className="text-muted-foreground text-sm" data-a11y-empty="scan-latest">
          No scan data available. Run a scan first: open <Link to="/scan/new" className="underline">New Scan</Link> in the dashboard, or run <code>quirk --config FILE</code> from a terminal.
        </p>
      </div>
    )
  }

  const { score, confidence, findings = [], meta } = data

  // Severity counts for bar chart
  const severityCounts = findings.reduce<Record<string, number>>((acc, f) => {
    acc[f.severity] = (acc[f.severity] ?? 0) + 1
    return acc
  }, {})
  const chartData = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].map((s) => ({
    severity: s,
    count: severityCounts[s] ?? 0,
  }))

  const scanDate = meta.scanned_at
    ? formatInstantDate(meta.scanned_at)
    : "Unknown"

  return (
    <div className="space-y-8">
      {/* Header row */}
      <div className="flex items-center justify-between">
        <div>
          <h1 style={{ fontSize: 20, fontWeight: 600 }} className="text-foreground">
            QU.I.R.K. — Scan Results
          </h1>
          {/* Edition sub-wordmark badge — only rendered for non-general verticals */}
          {vertical.id !== "general" && (
            <span
              className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-widest mt-0.5"
              style={{ color: vertical.accentColor }}
            >
              <vertical.Icon className="h-3 w-3" aria-hidden="true" />
              {vertical.label}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-3">
          {/* Phase 209 DELIV-02: real report-artifact downloads, distinct from
              the Export PDF button below (which prints the dashboard view).
              Placed to the LEFT per 209-UI-SPEC.md's locked layout. The whole
              group is gated on `manifest !== null` (rather than rendering
              buttons pre-emptively with a guessed disabled/enabled default)
              so a button's accessible name never exists in the DOM before its
              real availability is known — avoids a stale-click race against
              the async manifest fetch. */}
          {manifestLoading && (
            <span
              ref={loadingRef}
              role="status"
              tabIndex={-1}
              className="text-sm text-muted-foreground"
            >
              {selectedScanId ? "Checking reports for this scan..." : "Checking for reports..."}
            </span>
          )}
          {(manifest || manifestFailed) && (
          <>
          {manifestFailed ? (
            <>
              <span role="alert" className="text-sm text-destructive">
                The report list could not be loaded. Select Reload Report List to try again.
              </span>
              <Button ref={retryRef} variant="outline" size="sm" onClick={handleRetryManifest}>
                Reload Report List
              </Button>
            </>
          ) : (
            <span ref={captionRef} tabIndex={-1} className="text-sm text-muted-foreground">
              {allFormatsUnavailable(manifest)
                ? selectedScanId
                  ? "No report files for this scan. Select another scan or run a new one."
                  : "No report artifacts yet — run a scan first."
                : manifest?.scan_time
                  ? `Report from scan: ${formatInstantDate(manifest.scan_time)}`
                  : "Report artifacts found — scan time unknown"}
            </span>
          )}
          <UiTooltipProvider>
          <div
            className="flex items-center gap-2"
            aria-label="Download report artifacts"
            role="group"
            onFocus={() => {
              focusInGroupRef.current = true
            }}
            onBlur={(e) => {
              if (e.relatedTarget) focusInGroupRef.current = false
            }}
          >
            {REPORT_FORMATS.map(({ key, label, extension }) => {
              const avail = (manifest ?? unavailableManifest(FETCH_FAILED_REASON)).formats[key]
              const isAvailable = avail?.available ?? false
              const isLoading = downloadingFormats.has(key)
              const reason = avail?.reason ?? null

              const buttonEl = (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!isAvailable}
                  aria-disabled={isLoading ? true : undefined}
                  onClick={isAvailable ? () => {
                    // aria-disabled (not disabled) keeps focus on the button while it downloads.
                    if (isLoading) return
                    void handleDownloadFormat(key, extension)
                  } : undefined}
                >
                  {isLoading ? (
                    <><Loader2 className="mr-1 h-4 w-4 animate-spin" /> Preparing…</>
                  ) : (
                    <><Download className="mr-1 h-4 w-4" /> {label}</>
                  )}
                </Button>
              )

              if (isAvailable) {
                return <span key={key}>{buttonEl}</span>
              }

              // Unavailable: disabled buttons are not natively focusable, so
              // the reason is wrapped in a focusable span per the standard
              // Radix pattern (matches the Phase 202 drawer scroll-region
              // fix) — keyboard- and screen-reader-reachable, and `title`
              // keeps the reason in the DOM even when the tooltip is closed.
              return (
                <UiTooltip key={key}>
                  <UiTooltipTrigger asChild>
                    <span tabIndex={0} title={reason ?? undefined}>
                      {buttonEl}
                    </span>
                  </UiTooltipTrigger>
                  {reason && <UiTooltipContent>{reason}</UiTooltipContent>}
                </UiTooltip>
              )
            })}
          </div>
          </UiTooltipProvider>
          </>
          )}
          {downloadMessage && (
            <span role="alert" className="text-sm text-destructive">{downloadMessage}</span>
          )}
          {pdfMessage && (
            pdfMessage.tone === "error"
              ? <span role="alert" className="text-sm text-destructive">{pdfMessage.text}</span>
              : <span role="status" className="text-sm text-muted-foreground">{pdfMessage.text}</span>
          )}
          {/* Export PDF button — POST /api/export/pdf implemented in 05-06 (Wave 2, parallel).
               The endpoint exists by the time this plan executes. Button is fully wired. */}
          <Button
            onClick={handleExportPdf}
            disabled={pdfExporting}
            className="bg-accent text-accent-foreground hover:bg-accent/90"
            title="Export PDF — requires playwright install chromium"
          >
            {pdfExporting ? (
              <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Generating PDF...</>
            ) : (
              <><Download className="mr-2 h-4 w-4" /> Export PDF</>
            )}
          </Button>
        </div>
      </div>

      {/* VERDICT-01 / D-06: verdict layer renders unconditionally, above the
          gauges. Renders from the existing scan payload; gauges remain below
          as supporting evidence. */}
      <ExecutiveVerdict data={data} />

      {/* Phase 64 TREND-02: Regression alert (above score gauge) */}
      <RegressionAlertChip />

      {/* Vertical callout — only rendered when active vertical has a nav item */}
      {vertical.navItem !== null && (
        <div
          className="flex items-center justify-between gap-3 rounded-md border px-4 py-3"
          style={{ background: "var(--ds-accent-dim)", borderColor: "var(--ds-accent-bdr)" }}
        >
          <div className="flex items-center gap-2">
            <vertical.Icon
              className="h-4 w-4 flex-shrink-0"
              style={{ color: vertical.accentColor }}
              aria-hidden="true"
            />
            <span className="text-sm">
              <span className="font-semibold" style={{ color: vertical.accentColor }}>
                {vertical.label}
              </span>
              <span className="text-muted-foreground ml-2">
                View HIPAA § 164.312 Technical Safeguard mapping and PHI risk analysis for this scan.
              </span>
            </span>
          </div>
          <Link
            to={vertical.navItem.path}
            className="text-sm font-semibold flex-shrink-0 hover:underline"
            style={{ color: vertical.accentColor }}
          >
            {vertical.navItem.label} →
          </Link>
        </div>
      )}

      {/* UI-FIX-2: Coverage warning banner sits immediately above the score
          gauges Card (per UI-SPEC §4) so the coverage caveat is visually
          adjacent to the scores it qualifies. Moved after RegressionAlertChip. */}
      {merge?.coverage_warning && (() => {
        const warning = merge.coverage_warning as { missing_sensors?: string[]; reason?: string }
        const missingSensors: string[] = Array.isArray(warning.missing_sensors)
          ? (warning.missing_sensors as string[])
          : []
        const missingCount = missingSensors.length
        // Guard: never render "0 sensors did not contribute" — empty missing_sensors
        // means coverage is complete.  An empty coverage_warning_json object ({})
        // or a future migration row with no missing_sensors must not fire this banner
        // (WR-03).
        if (missingCount === 0) return null
        return (
          <div
            className="flex items-start gap-3 rounded-md border px-4 py-3 mb-6"
            style={{
              background: "var(--ds-high-dim)",
              borderColor: "var(--ds-high-bdr)",
            }}
            role="alert"
            aria-live="polite"
          >
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" style={{ color: "var(--ds-high)" }} aria-hidden="true" />
            <div className="flex flex-col gap-1">
              <span className="text-sm font-semibold">Incomplete sensor coverage</span>
              <span className="text-sm text-muted-foreground">
                {missingCount} sensor{missingCount !== 1 ? "s" : ""} did not contribute to this merge.
                Scores may understate risk in uncovered segments.
                {missingSensors.length > 0 && (
                  <> Missing: <span className="font-mono text-xs">{missingSensors.join(", ")}</span>.</>
                )}
              </span>
            </div>
          </div>
        )
      })()}

      {/* Score gauges row */}
      <Card>
        <CardContent className="pt-6">
          <div className="flex flex-wrap justify-around gap-7">
            <div className="flex flex-col items-center gap-1">
              {/* Phase 188 SCORE-06 / T-188-13: a not-computed score (zero
                  domains assessed) must never coerce to a 0 gauge — render an
                  explicit placeholder + statement instead. */}
              {score.score === null ? (
                <div className="flex flex-col items-center gap-2">
                  <div
                    className="flex items-center justify-center text-muted-foreground"
                    style={{ width: 160, height: 160 / 2 + 20 }}
                  >
                    {/* Phase 278 D-17: a server failure reads "Not computed",
                        not a dash a reader could take for an unassessed score. */}
                    <span style={{ fontSize: score.not_computed_reason ? 20 : 28, fontWeight: 600 }}>
                      {score.not_computed_reason ? "Not computed" : "—"}
                    </span>
                  </div>
                  <span
                    className="text-muted-foreground"
                    style={{ fontSize: 12, fontWeight: 600, textAlign: "center" }}
                  >
                    Overall Readiness
                  </span>
                </div>
              ) : (
                <ScoreGauge
                  score={score.score}
                  label="Overall Readiness"
                  size={160}
                  isOverall
                />
              )}
              <Badge
                variant={confidence.confidence_score === null
                  ? "outline"
                  : (CONFIDENCE_BADGE_VARIANT[confidence.confidence_rating] ?? "outline")}
                className="mt-1 text-xs font-semibold"
              >
                {confidence.confidence_score === null ? "Confidence not computed"
                  : confidence.confidence_rating === "HIGH" ? "High Confidence"
                  : confidence.confidence_rating === "MEDIUM" ? "Medium Confidence"
                  : confidence.confidence_rating === "LOW" ? "Low Confidence"
                  : confidence.confidence_rating === "VERY_LOW" ? "Very Low Confidence"
                  : "No Data"}
              </Badge>
              {/* SCORE-04 / D-09/D-10 (184.4): band-cap reason annotation on the
                  readiness headline — the exact surface BACK-89 was filed against.
                  score.rating_cap_reason is None/undefined when the band was NOT
                  capped, so this renders nothing in the common case. */}
              {score.rating_cap_reason && (
                <span className="score-cap-reason mt-1 text-xs text-muted-foreground text-center max-w-[180px]">
                  {score.rating_cap_reason}
                </span>
              )}
              {/* Phase 188 SCORE-06: explicit not-computed statement — absent
                  when a score IS computed. WR-05: sourced from the generated
                  score-strings.json artifact, never a hardcoded second copy. */}
              {score.score === null && (
                <span className="mt-1 text-xs text-muted-foreground text-center max-w-[180px] font-semibold">
                  {/* Phase 278 D-16/D-17: the API's own reason, verbatim, when the
                      server failed; the zero-domains statement otherwise. */}
                  {score.not_computed_reason ?? scoreStrings.not_computed_statement}
                </span>
              )}
              {/* Phase 188 SCORE-06 (T-188-15): mandatory coverage disclosure
                  next to the overall gauge, on every surface. Absent for a
                  pre-188 payload — absence is not an error state. */}
              {score.coverage_disclosure && (
                <span className="mt-1 text-xs text-muted-foreground text-center max-w-[180px]">
                  {score.coverage_disclosure}
                </span>
              )}
              {/* 188 review WR-06: scoring-version comparability disclosure —
                  the API threads scoring_version/scoring_version_note through
                  ScoreData precisely so this surface can render it (mirrors
                  the HTML template's .scoring-version element). Absent for a
                  pre-188 payload — absence is not an error state. */}
              {score.scoring_version && (
                <span
                  className="scoring-version mt-1 text-xs text-muted-foreground text-center max-w-[180px]"
                  title={score.scoring_version_note}
                >
                  Scoring version: {score.scoring_version}
                </span>
              )}
              {/* Phase 258 D-03: the calibration this score was computed under —
                  the API's note verbatim when not recorded, else the profile. */}
              <CalibrationNote
                profile={score.calibration_profile}
                recorded={score.calibration_recorded}
                note={score.calibration_note}
                className="mt-1 text-center max-w-[180px]"
              />
            </div>
            <SubscoreSlot score={score.subscores.hygiene} label="Hygiene" maxValue={25} />
            <SubscoreSlot score={score.subscores.modern_tls} label="Modern TLS" maxValue={25} />
            <SubscoreSlot score={score.subscores.identity_trust} label="Identity" maxValue={25} />
            <SubscoreSlot score={score.subscores.agility_signals} label="Agility" maxValue={25} />
            <SubscoreSlot score={score.subscores.data_at_rest} label="Data at Rest" maxValue={25} />
            <SubscoreSlot score={score.subscores.data_in_motion} label="Data in Motion" maxValue={25} />
            {/* Phase 111: Per-segment gauges — only rendered when merge data present.
                Phase 199 TRIAGE-10: per_segment_scores values are now nullable
                (an unassessed segment carries null, never a fabricated 0), so this
                renders via SubscoreSlot — the same SCORE-06 em-dash placeholder
                used for the six subscores above — instead of piping straight into
                ScoreGauge, whose score prop is number (null/maxValue yields NaN). */}
            {merge?.per_segment_scores && Object.entries(merge.per_segment_scores).map(([seg, segScore]) => {
              const truncatedLabel = seg.length > 16 ? seg.slice(0, 15) + "…" : seg
              return (
                <SubscoreSlot
                  key={seg}
                  score={segScore}
                  label={truncatedLabel}
                  maxValue={100}
                />
              )
            })}
          </div>
        </CardContent>
      </Card>

      {/* Phase 258 D-04 / D-06: the merged view's calibration and what the
          sensors did not scan. An older sensor's push reads "not reported",
          never "no skips". Host/segment are sensor-supplied strings rendered
          as React text only (T-258-23). */}
      {merge && (
        <CalibrationNote
          profile={merge.calibration_profile}
          recorded={merge.calibration_recorded}
          note={merge.calibration_note}
          className="block"
        />
      )}
      {merge && ((merge.coverage_skips?.length ?? 0) > 0 || (merge.sensors_without_skip_reporting?.length ?? 0) > 0) && (
        <Card>
          <section aria-labelledby="merged-skipped-surfaces-heading">
            <CardHeader className="pb-3">
              <h2 id="merged-skipped-surfaces-heading" style={{ fontSize: 16, fontWeight: 600 }}>
                Skipped surfaces (not scanned)
              </h2>
            </CardHeader>
            <CardContent>
              <ul className="space-y-1 text-sm">
                {(merge.coverage_skips ?? []).map((skip, idx) => (
                  <li key={`skip-${idx}`}>
                    {/* 267-02 D-14: a merged skip's host is the scanner label,
                        so the sensor id comes first to say whose coverage it is. */}
                    {(skip.sensor_id
                      ? [skip.sensor_id, skip.host].filter(Boolean).join(" — ")
                      : (skip.host ?? "unknown host"))} — {humanSkipCategory(skip.category)}
                    {skip.segment ? ` (segment ${skip.segment})` : ""}
                  </li>
                ))}
                {(merge.sensors_without_skip_reporting ?? []).map((sensorId) => (
                  <li key={`sensor-${sensorId}`} className="text-muted-foreground">
                    {sensorId} — Sensor version does not report skipped surfaces
                  </li>
                ))}
              </ul>
            </CardContent>
          </section>
        </Card>
      )}

      {/* Severity breakdown */}
      <Card>
        <CardHeader>
          <CardTitle style={{ fontSize: 20, fontWeight: 600 }}>Severity Breakdown</CardTitle>
        </CardHeader>
        <CardContent>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={chartData} layout="vertical" margin={{ left: 8, right: 32 }}>
              <XAxis type="number" tick={{ fontSize: 12 }} />
              <YAxis type="category" dataKey="severity" tick={{ fontSize: 12 }} width={72} />
              {/* Phase 185 D-tooltip: deliberately theme-aware. All three colors are
                  token-driven (--popover / --popover-foreground / --border) rather than
                  hand-set literals, so a future fourth related color cannot be silently
                  forgotten the way `itemStyle` was on 2026-09-06 (series text rendered
                  dark-on-dark). See executive-tooltip-contrast-guard.test.ts. */}
              <Tooltip
                contentStyle={{
                  background: "hsl(var(--popover))",
                  border: "1px solid hsl(var(--border))",
                }}
                labelStyle={{ color: "hsl(var(--popover-foreground))" }}
                itemStyle={{ color: "hsl(var(--popover-foreground))" }}
              />
              <Bar dataKey="count" radius={[0, 4, 4, 0]}>
                {chartData.map((entry) => (
                  <Cell key={entry.severity} fill={SEVERITY_COLORS[entry.severity] ?? "hsl(var(--status-neutral))"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      {/* Phase 67 RESUME-02: Scanner Status card — only shown when there are partial failures */}
      {data.partial_failures && data.partial_failures.length > 0 && (
        <ScannerStatusCard failures={data.partial_failures} />
      )}

      {/* Scan metadata */}
      <p className="text-muted-foreground" style={{ fontSize: 14 }}>
        Scan date: {scanDate} &nbsp;·&nbsp; {meta.total_endpoints} endpoint(s) scanned &nbsp;·&nbsp; {meta.total_findings} finding(s)
      </p>
    </div>
  )
}
