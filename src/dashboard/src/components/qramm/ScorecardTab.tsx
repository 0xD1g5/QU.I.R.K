import { useState, useContext, useMemo } from "react"
import { RadarChart, PolarGrid, PolarAngleAxis, Radar } from "recharts"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Loader2 } from "lucide-react"
import { QRAMMContext } from "@/context/QRAMMContext"
import { fetchApi } from "@/lib/api"
import {
  DIMENSIONS,
  MATURITY_LABEL,
  MATURITY_BADGE_CLASS,
  MATURITY_BAR_CLASS,
  dimensionMaturityLevel,
  DIMENSION_COUNT,
} from "@/lib/qramm-constants"
import { getBenchmarks } from "@/lib/qramm-benchmarks"
import {
  isDimensionAssessed,
  ASSESSMENT_LABEL,
  ASSESSMENT_BADGE_VARIANT,
  dimensionStateFromAnswered,
  dimensionsAssessedLabel,
  notAssessedCountLabel,
  overallDisplayState,
  overallMaturityLabel,
  suppressedOverallLabel,
  unansweredAreasInAssessedDimensions,
  unansweredAreasSentence,
  type AssessmentState,
} from "@/lib/qramm-assessment"
import type { QRAMMScoreResponse } from "@/types/api"

interface ScorecardTabProps {
  /** Lookup map from question number to dimension string, derived from the catalog. */
  qnToDim: Map<number, string>
  /** Phase 279 D-22: question number to practice area ("1.2"), from the same catalog. Required (review IN-04): leaving it out would silently drop the unanswered-areas sentence. */
  qnToArea: Map<number, string>
  /** D-15: the question catalog failed to load, so per-dimension progress cannot be derived. */
  questionsError?: boolean
}

export function ScorecardTab({ qnToDim, qnToArea, questionsError = false }: ScorecardTabProps) {
  const ctx = useContext(QRAMMContext)
  const [calculating, setCalculating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Compute completion percentages per dimension using the authoritative catalog
  // lookup rather than hard-coded question-number arithmetic.
  const completionByDim = useMemo(() => {
    const answered: Record<string, number> = {}
    const totals: Record<string, number> = {}
    for (const [qn, dim] of qnToDim) {
      totals[dim] = (totals[dim] ?? 0) + 1
      const a = ctx.answers.get(qn)
      if (a?.answer_value != null) answered[dim] = (answered[dim] ?? 0) + 1
    }
    return Object.fromEntries(
      DIMENSIONS.map(d => [
        d,
        {
          answered: answered[d] ?? 0,
          total: totals[d] ?? 0,
          pct: totals[d] ? Math.round(((answered[d] ?? 0) / totals[d]) * 100) : 0,
        },
      ])
    ) as Record<string, { answered: number; total: number; pct: number }>
  }, [ctx.answers, qnToDim])

  // Phase 231 D-07: assessed = at least one answered question (shared predicate); 0.0 is also SCOREFIX-02's placeholder, so never test the score.
  const assessedByDim = useMemo(
    () =>
      Object.fromEntries(
        DIMENSIONS.map(d => [d, isDimensionAssessed(completionByDim[d].answered)])
      ) as Record<string, boolean>,
    [completionByDim],
  )
  // D-15: with no catalog every dimension would read 0 answered; never report that as "Not assessed".
  const notAssessedCount = questionsError ? 0 : DIMENSIONS.filter(d => !assessedByDim[d]).length

  // Phase 234 D-15/D-25: compare live answered counts with the counts saved with the score.
  // W2: an unscored session has nothing to be stale, so it keeps today's statuses (Python's
  // score_data-is-None branch). A count missing for one dimension inside the saved blob reads
  // stale for that dimension (234-02 Deviation 2, T-234-02): it can never vouch for answers.
  const scoredAnswered = ctx.scoreResult?.answered_by_dimension
  const scoreHasCounts = ctx.scoreResult == null || scoredAnswered !== undefined
  // Phase 257 D-26 (SCORE-21): then compare the answer values saved with the score against the live
  // answers, so a changed answer with an unchanged count reads stale. A score saved before 257 has no
  // answers_by_dimension and keeps the count comparison; a dimension missing from a present map
  // reads {} (never vouches for live answers), as on the server.
  const scoredAnswerMaps = ctx.scoreResult?.answers_by_dimension as unknown
  const scoreHasAnswerMaps =
    scoredAnswerMaps != null && typeof scoredAnswerMaps === "object" && !Array.isArray(scoredAnswerMaps)
  const liveAnswersByDim = useMemo(() => {
    const out: Record<string, Record<string, number>> = Object.fromEntries(DIMENSIONS.map(d => [d, {}]))
    for (const [qn, dim] of qnToDim) {
      const value = ctx.answers.get(qn)?.answer_value
      if (value != null && out[dim]) out[dim][String(qn)] = value
    }
    return out
  }, [ctx.answers, qnToDim])
  const stateByDim = useMemo(() => {
    const out: Record<string, AssessmentState> = {}
    for (const d of DIMENSIONS) {
      const count = scoredAnswered?.[d]
      const dimHasCount =
        scoreHasCounts && (ctx.scoreResult == null || typeof count === "number")
      out[d] = dimensionStateFromAnswered(
        d,
        completionByDim[d].answered,
        typeof count === "number" ? count : undefined,
        dimHasCount,
        scoreHasAnswerMaps ? ((scoredAnswerMaps as Record<string, unknown>)[d] ?? {}) : undefined,
        liveAnswersByDim[d],
      )
    }
    return out
  }, [
    ctx.scoreResult,
    scoredAnswered,
    scoreHasCounts,
    completionByDim,
    scoreHasAnswerMaps,
    scoredAnswerMaps,
    liveAnswersByDim,
  ])
  // Phase 279 D-22/D-25: why a dimension score reads 0. Areas from the catalog and the live answers;
  // only for a saved score, and only the unanswered areas of dimensions that are assessed and not
  // stale. Never under a catalog error (no catalog, no areas).
  const unansweredSentence = useMemo(() => {
    if (ctx.scoreResult == null || questionsError) return null
    const answeredAreas = new Set<string>()
    const areas = new Map<string, { dimension: string; area: string; answered: boolean }>()
    for (const [qn, dim] of qnToDim) {
      const area = qnToArea.get(qn)
      if (area === undefined) continue
      if (ctx.answers.get(qn)?.answer_value != null) answeredAreas.add(area)
      areas.set(area, { dimension: dim, area, answered: false })
    }
    const list = [...areas.values()].map((a) => ({ ...a, answered: answeredAreas.has(a.area) }))
    return unansweredAreasSentence(unansweredAreasInAssessedDimensions(list, stateByDim))
  }, [ctx.scoreResult, ctx.answers, qnToDim, qnToArea, questionsError, stateByDim])
  const staleByDim = useMemo(
    () =>
      Object.fromEntries(
        DIMENSIONS.map(d => [d, ctx.scoreResult != null && stateByDim[d] === "stale"])
      ) as Record<string, boolean>,
    [ctx.scoreResult, stateByDim],
  )
  const anyStale = !questionsError && DIMENSIONS.some(d => staleByDim[d])
  // D-25/D-27: a legacy or stale score's overall never reads as a maturity level.
  const overallState = overallDisplayState(ctx.scoreResult, anyStale)
  const overallSuppressed = suppressedOverallLabel(overallState)

  // Approximate maturity distribution by bucketing each dimension's score.
  // When every dimension's score is null (Phase 74 "Indeterminate" sentinel),
  // we render an em-dash row in place of bars rather than a row of zero-width
  // bars — see D-10 (WR-11).
  const maturityDist = useMemo(() => {
    const dist: Record<number, number> = { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0 }
    if (!ctx.scoreResult) return dist
    for (const dim of DIMENSIONS) {
      if (!isDimensionAssessed(completionByDim[dim].answered)) continue
      if (staleByDim[dim]) continue  // D-15: a stale dimension never counts toward a maturity level
      const dscore = ctx.scoreResult.dimensions[dim]?.score
      if (dscore == null) continue
      dist[dimensionMaturityLevel(dscore)] += 1
    }
    return dist
  }, [ctx.scoreResult, completionByDim, staleByDim])

  const isIndeterminate = useMemo(() => {
    if (!ctx.scoreResult) return false
    if (ctx.scoreResult.maturity === "Indeterminate") return true
    return DIMENSIONS.every(
      (dim) => ctx.scoreResult!.dimensions[dim]?.score == null,
    )
  }, [ctx.scoreResult])

  async function handleCalculate() {
    if (!ctx.sessionId) return
    setCalculating(true)
    setError(null)
    try {
      const resp = await fetchApi(`/api/qramm/sessions/${ctx.sessionId}/score`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile_multiplier: ctx.profile?.multiplier ?? null,
        }),
      })
      if (!resp.ok) {
        setError("Could not calculate score — check your connection and try again")
        return
      }
      const json: QRAMMScoreResponse = await resp.json()
      ctx.setScoreResult(json)
    } catch {
      setError("Could not calculate score — check your connection and try again")
    } finally {
      setCalculating(false)
    }
  }

  const benchmarks = getBenchmarks(ctx.profile?.industry)

  // D-18 IN-04 / U-09: a not-assessed dimension's radar tick reads "{DIM}" then "(not assessed)" on
  // a second line. A tick render function is a prop value, so the Recharts children stay mounted.
  // The plotted ?? 0 below stays; under a catalog error the suffix is suppressed (Pitfall 11).
  // Review IN-05: keep the textAnchor Recharts computes per axis (start/end on the side
  // axes, so their labels sit outward of the tick point), and on the top axis stack the
  // second line upward, away from the grid, rather than down into it.
  function renderAxisTick(props: {
    x?: number | string
    y?: number | string
    cy?: number | string
    textAnchor?: string
    payload?: { value?: unknown }
  }) {
    const x = Number(props.x ?? 0)
    const y = Number(props.y ?? 0)
    const anchor = props.textAnchor === "start" || props.textAnchor === "end" ? props.textAnchor : "middle"
    const isTopAxis = anchor === "middle" && props.cy != null && y < Number(props.cy)
    // 269-1 UAT: text sits on its baseline, so a centred label under the bottom vertex rose back
    // onto the ring. Drop it by about a cap height so it hangs below the vertex instead.
    const isBottomAxis = anchor === "middle" && props.cy != null && y > Number(props.cy)
    const dim = String(props.payload?.value ?? "")
    const notAssessedTick = !questionsError && assessedByDim[dim] === false
    return (
      <text
        x={x}
        y={y}
        textAnchor={anchor}
        fill="hsl(var(--muted-foreground))"
        fontSize={12}
        className="recharts-text recharts-polar-angle-axis-tick-value"
      >
        <tspan x={x} dy={isBottomAxis ? 10 : 0}>{dim}</tspan>
        {notAssessedTick && (
          <tspan x={x} dy={isTopAxis ? -16 : 16}>
            (not assessed)
          </tspan>
        )}
      </text>
    )
  }

  const chartData = DIMENSIONS.map((dim) => ({
    axis: dim,
    score: ctx.scoreResult?.dimensions[dim]?.score ?? 0,
    benchmark: benchmarks
      ? benchmarks[dim.toLowerCase() as keyof typeof benchmarks]
      : 0,
  }))

  return (
    <div className="space-y-6 pt-4">
      {/* Calculate Score action */}
      <Card>
        <CardContent className="p-4 space-y-3">
          <Button
            variant="default"
            className="w-full"
            onClick={handleCalculate}
            disabled={calculating}
          >
            {calculating ? (
              <>
                <Loader2 className="animate-spin mr-2 h-4 w-4" />
                Calculating...
              </>
            ) : (
              "Calculate Score"
            )}
          </Button>
          {error && (
            <p className="text-sm text-destructive">{error}</p>
          )}
        </CardContent>
      </Card>

      {/* Main content: radar + maturity distribution */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Left: RadarChart (span 3) */}
        <div className="lg:col-span-3">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Dimension Radar</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col items-center">
              {/* 269-1 UAT: the side labels' "(not assessed)" line is ~84px wide, so the chart must
                  leave ~100px beside the ring. The svg scales down to its card on narrow screens
                  (Recharts sets a viewBox; CSS width outranks the svg width attribute), so the
                  labels shrink with the ring instead of being clipped. Measured by the E2E smoke
                  test's "qramm-radar" phase. */}
              <RadarChart
                width={380}
                height={320}
                outerRadius={84}
                margin={{ top: 24, right: 24, bottom: 24, left: 24 }}
                style={{ width: "100%", maxWidth: 380, height: "auto" }}
                className="[&>svg]:block [&>svg]:h-auto [&>svg]:w-full"
                data={chartData}
                aria-label="QRAMM radar chart showing dimension scores"
                role="img"
              >
                <PolarGrid stroke="hsl(var(--border))" />
                <PolarAngleAxis dataKey="axis" tick={renderAxisTick} />
                <Radar
                  name="Assessment"
                  dataKey="score"
                  fill="hsl(var(--accent))"
                  fillOpacity={ctx.scoreResult ? 0.2 : 0}
                  stroke="hsl(var(--accent))"
                  strokeOpacity={ctx.scoreResult ? 1 : 0}
                  isAnimationActive={false}
                />
                <Radar
                  name="Benchmark"
                  dataKey="benchmark"
                  fill="rgba(110, 122, 149, 0.15)"
                  fillOpacity={ctx.scoreResult && benchmarks ? 1 : 0}
                  stroke="hsl(var(--muted-foreground))"
                  strokeOpacity={ctx.scoreResult && benchmarks ? 1 : 0}
                  strokeDasharray="4 2"
                  isAnimationActive={false}
                />
              </RadarChart>
              {!ctx.scoreResult && (
                <p className="text-xs text-muted-foreground mt-4 text-center max-w-[280px]">
                  Answer questions across all dimensions, then click Calculate Score to generate your QRAMM scorecard.
                </p>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right: Maturity distribution (span 2) */}
        <div className="lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Maturity Distribution</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {([4, 3, 2, 1, 0] as const).map((level) => {
                const count = maturityDist[level] ?? 0
                return (
                  <div key={level} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold">{MATURITY_LABEL[level]}</span>
                      <span className="font-data text-sm">
                        {ctx.scoreResult && !isIndeterminate ? count : "—"}
                      </span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-muted">
                      {ctx.scoreResult && !isIndeterminate && (
                        <div
                          data-testid={`maturity-bar-${level}`}
                          className={`h-2 rounded-full ${MATURITY_BAR_CLASS[level]}`}
                          style={{ width: `${(count / DIMENSION_COUNT) * 100}%` }}
                        />
                      )}
                    </div>
                  </div>
                )
              })}
              {ctx.scoreResult && notAssessedCount >= 1 && (
                <p className="text-xs text-muted-foreground" data-testid="maturity-not-assessed">
                  {notAssessedCountLabel(notAssessedCount)}
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Phase 234 D-23: overall QRAMM over assessed dimensions, with "N of 4 dimensions assessed". */}
      {ctx.scoreResult && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Overall Maturity</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {/* D-25: a score saved before Phase 234 averaged unassessed dimensions in as 0, so it
                shows Recalculate; D-27: a score whose answers changed since it was saved shows
                Stale. Neither shows a maturity level or a count. */}
            <div className="flex items-baseline gap-3">
              <span
                className={overallSuppressed != null ? "text-sm font-semibold" : "font-data text-2xl"}
                data-testid="qramm-overall"
              >
                {overallSuppressed != null
                  ? overallSuppressed
                  : typeof ctx.scoreResult.overall === "number"
                    ? ctx.scoreResult.overall.toFixed(2)
                    : "—"}
              </span>
              {overallSuppressed == null && (
                <span className="text-sm font-semibold" data-testid="qramm-overall-maturity">
                  {overallMaturityLabel(ctx.scoreResult.overall)}
                </span>
              )}
            </div>
            {overallSuppressed == null &&
              typeof ctx.scoreResult.dimensions_assessed === "number" && (
                <p className="text-xs text-muted-foreground" data-testid="qramm-dimensions-assessed">
                  {dimensionsAssessedLabel(
                    ctx.scoreResult.dimensions_assessed,
                    ctx.scoreResult.dimensions_total ?? DIMENSION_COUNT,
                  )}
                </p>
              )}
            {anyStale && (
              <p className="text-xs text-muted-foreground" data-testid="qramm-score-stale">
                {ASSESSMENT_LABEL.stale}: answers changed after this score was saved
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Dimension summary table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Dimension Summary</CardTitle>
        </CardHeader>
        <CardContent>
          {questionsError ? (
            <p className="text-sm text-muted-foreground">
              The question catalog could not be loaded, so per-dimension progress is unavailable.
            </p>
          ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="text-xs font-semibold uppercase tracking-[0.08em]">
                  Dimension
                </TableHead>
                <TableHead className="text-xs font-semibold">Raw Score</TableHead>
                <TableHead className="text-xs font-semibold">Weighted Score</TableHead>
                <TableHead className="text-xs font-semibold">Industry Benchmark</TableHead>
                <TableHead className="text-xs font-semibold">Maturity Level</TableHead>
                <TableHead className="text-xs font-semibold">Completion %</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {DIMENSIONS.map((dim) => {
                const d = ctx.scoreResult?.dimensions[dim]
                const benchmark = benchmarks
                  ? benchmarks[dim.toLowerCase() as keyof typeof benchmarks]
                  : null
                // Phase 74 "Indeterminate" sentinel: d.score can be null even
                // when d itself is present. Guard with a numeric typeof check
                // before invoking .toFixed / Math.round (D-10 null-safety).
                // D-21a: a not-assessed dimension's stored 0.0 is a placeholder, not a measurement.
                // Phase 234: both read from the shared rule (dimensionStateFromAnswered), so its
                // pending-first precedence holds here too; never re-derived locally.
                const notAssessed = ctx.scoreResult != null && stateByDim[dim] === "not-assessed"
                // D-15: a stale dimension's saved score no longer describes its answers.
                const stale = staleByDim[dim]
                const dscore =
                  !notAssessed && !stale && typeof d?.score === "number" ? d.score : null
                const dweighted =
                  !notAssessed && !stale && typeof d?.weighted === "number" ? d.weighted : null
                const maturityInt = dscore != null ? dimensionMaturityLevel(dscore) : null
                return (
                  <TableRow key={dim}>
                    <TableCell className="text-sm">{dim}</TableCell>
                    <TableCell className="font-data">
                      {dscore != null ? dscore.toFixed(2) : "—"}
                    </TableCell>
                    <TableCell className="font-data">
                      {dweighted != null ? dweighted.toFixed(2) : "—"}
                    </TableCell>
                    <TableCell className="font-data">
                      {benchmark != null ? benchmark.toFixed(2) : "—"}
                    </TableCell>
                    <TableCell>
                      {notAssessed ? (
                        <Badge variant="secondary">{ASSESSMENT_LABEL["not-assessed"]}</Badge>
                      ) : stale ? (
                        <Badge variant={ASSESSMENT_BADGE_VARIANT.stale}>{ASSESSMENT_LABEL.stale}</Badge>
                      ) : maturityInt != null ? (
                        <Badge className={MATURITY_BADGE_CLASS[maturityInt]}>
                          {MATURITY_LABEL[maturityInt]}
                        </Badge>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                    <TableCell className="font-data">
                      {completionByDim[dim].pct}%
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
          )}
          {unansweredSentence != null && (
            <p
              className="text-xs text-muted-foreground mt-2"
              data-testid="qramm-unanswered-areas"
            >
              {unansweredSentence}
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
