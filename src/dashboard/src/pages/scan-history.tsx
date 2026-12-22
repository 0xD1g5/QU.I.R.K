import { Fragment, useState } from "react"
import { useNavigate } from "react-router-dom"
import { ChevronDown, ChevronRight } from "lucide-react"
import { useScanList } from "@/hooks/useScanList"
import { formatDateTimeShort } from "@/lib/datetime"
import type { ScanSession } from "@/types/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table"
import { PageSpinner } from "@/components/PageSpinner"
import { EmptyStateCard } from "@/components/EmptyStateCard"
import { ScanCoverageChip } from "@/components/ScanCoverageChip"
import { ReportsDialog } from "@/components/ReportsDialog"
import { CalibrationNote } from "@/components/CalibrationNote"
import { Card, CardContent } from "@/components/ui/card"

const SEVERITY_STYLES: Record<string, string> = {
  HIGH: "bg-[hsl(var(--risk-badge-high))] text-[hsl(var(--risk-badge-high-foreground))]",
  MEDIUM: "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  LOW: "bg-[hsl(var(--chart-tls))] text-[hsl(var(--chart-tls-foreground))]",
}

export function ScanHistoryPage() {
  const navigate = useNavigate()
  const { sessions, loading, error } = useScanList()
  const [selectedRaw, setSelected] = useState<string[]>([])
  const [expandedScanId, setExpandedScanId] = useState<string | null>(null)

  // 237 D-09: a missing status (older server) is a complete scan.
  const isRunning = (s: ScanSession) => s.status === "running"
  const isNonComplete = (s: ScanSession) => !!s.status && s.status !== "complete"
  const hasNonComplete = sessions.some(isNonComplete)
  // 264 D-07: a scoring failure withholds the counts too, but is not a
  // completion state, so it never raises the page's non-complete notice.
  const countsUnavailable = (s: ScanSession) => isNonComplete(s) || !!s.score_error

  // A row selected before its status arrived as running must not count as selected (derived, not an effect).
  const runningIds = new Set(sessions.filter(isRunning).map(s => s.scan_id))
  const selected = selectedRaw.filter(id => !runningIds.has(id))

  function handleToggleExpand(scanId: string) {
    setExpandedScanId(prev => (prev === scanId ? null : scanId))
  }

  function handleCheck(scanId: string, checked: boolean) {
    if (checked && sessions.some(s => s.scan_id === scanId && isRunning(s))) return
    setSelected(prev => {
      if (!checked) return prev.filter(id => id !== scanId)
      const next = [...prev, scanId]
      return next.length > 2 ? next.slice(next.length - 2) : next  // FIFO drop oldest (D-05)
    })
  }

  function handleClone(s: ScanSession) {
    const params = new URLSearchParams()
    // D-09: a session with a job id and a profile can restore its full config.
    if (s.job_id && s.profile !== null) params.set("clone", s.job_id)
    if (s.target) params.set("target", s.target)
    if (s.profile) params.set("profile", s.profile)
    if (s.calibration) params.set("calibration", s.calibration)
    if (s.profile === null) params.set("reconstructed", "1")  // amber notice trigger
    navigate(`/scan/new?${params.toString()}`)
  }

  function handleCompare() {
    const [s1, s2] = selected
    const sess1 = sessions.find(s => s.scan_id === s1)!
    const sess2 = sessions.find(s => s.scan_id === s2)!
    const newer = sess1.scanned_at >= sess2.scanned_at ? s1 : s2
    const older = newer === s1 ? s2 : s1
    navigate(`/compare?a=${encodeURIComponent(newer)}&b=${encodeURIComponent(older)}`)
  }

  if (loading) return <PageSpinner ariaLabel="Loading scan history" />

  if (error) {
    return (
      <Card>
        <CardContent className="py-6 text-sm text-destructive">
          Could not load scan history. Check that the QUIRK server is running and reload the page.
        </CardContent>
      </Card>
    )
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold" tabIndex={-1}>Scan History</h1>
        <p className="text-sm text-muted-foreground">All scans — select any two to compare</p>
        {hasNonComplete && (
          <p className="text-sm text-muted-foreground">Scores and finding counts are shown only for completed scans.</p>
        )}
      </div>

      {sessions.length === 0 ? (
        <EmptyStateCard emptyFor="scans" message="No scans yet — open New Scan in the dashboard, or run quirk --config FILE from a terminal, to see history here." />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-10"></TableHead>
              <TableHead className="w-10"></TableHead>
              <TableHead>Date</TableHead>
              <TableHead>Target</TableHead>
              <TableHead>Profile</TableHead>
              <TableHead>Score</TableHead>
              <TableHead>High</TableHead>
              <TableHead>Med</TableHead>
              <TableHead>Low</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sessions.map(s => (
              <Fragment key={s.scan_id}>
              <TableRow>
                <TableCell>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`${expandedScanId === s.scan_id ? "Collapse" : "Expand"} coverage detail for scan from ${formatDateTimeShort(s.scanned_at)}`}
                    onClick={() => handleToggleExpand(s.scan_id)}
                  >
                    {expandedScanId === s.scan_id ? (
                      <ChevronDown className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-4 w-4" aria-hidden="true" />
                    )}
                  </Button>
                </TableCell>
                <TableCell>
                  <Checkbox
                    checked={selected.includes(s.scan_id)}
                    onCheckedChange={(checked: boolean | "indeterminate") =>
                      handleCheck(s.scan_id, checked === true)
                    }
                    disabled={isRunning(s)}
                    aria-label={
                      isRunning(s)
                        ? `Scan from ${formatDateTimeShort(s.scanned_at)} is still running and cannot be compared`
                        : `Select scan from ${formatDateTimeShort(s.scanned_at)}`
                    }
                  />
                </TableCell>
                <TableCell className="text-sm">
                  {formatDateTimeShort(s.scanned_at)}
                </TableCell>
                <TableCell className="text-sm">
                  {s.target ?? <span className="text-muted-foreground">—</span>}
                </TableCell>
                <TableCell className="text-sm">
                  {s.profile ?? <span className="text-muted-foreground">—</span>}
                </TableCell>
                <TableCell className="font-data text-sm">
                  {/* 188 review CR-04: null score = not computed — render an
                      honest placeholder, never a fabricated 0. */}
                  {s.status === "running" ? (
                    <Badge variant="outline" aria-label="status: Running">Running</Badge>
                  ) : s.status === "incomplete" ? (
                    <Badge aria-label="status: Incomplete" className="bg-[hsl(var(--status-neutral))] text-white text-xs">Incomplete</Badge>
                  ) : s.score_error ? (
                    <>
                      {/* 264 D-07: scoring raised for this session; no number exists. */}
                      <Badge aria-label="score: unavailable" title="This session could not be scored; see the server log." className="bg-[hsl(var(--status-neutral))] text-white text-xs">Score unavailable</Badge>
                      <CalibrationNote
                        profile={s.calibration_profile}
                        recorded={s.calibration_recorded}
                        note={s.calibration_note}
                        className="block font-sans"
                      />
                    </>
                  ) : (
                    <>
                      {s.score ?? <span className="text-muted-foreground">—</span>}
                      {/* Phase 258 D-03: this scan's own calibration, never another scan's. */}
                      <CalibrationNote
                        profile={s.calibration_profile}
                        recorded={s.calibration_recorded}
                        note={s.calibration_note}
                        className="block font-sans"
                      />
                    </>
                  )}
                </TableCell>
                <TableCell>
                  {countsUnavailable(s) ? (
                    <span className="text-muted-foreground" aria-label="not counted">—</span>
                  ) : (
                    <Badge className={`${SEVERITY_STYLES.HIGH} font-semibold text-xs font-data`}>
                      {s.finding_counts.high}
                    </Badge>
                  )}
                </TableCell>
                <TableCell>
                  {countsUnavailable(s) ? (
                    <span className="text-muted-foreground" aria-label="not counted">—</span>
                  ) : (
                    <Badge className={`${SEVERITY_STYLES.MEDIUM} font-semibold text-xs font-data`}>
                      {s.finding_counts.medium}
                    </Badge>
                  )}
                </TableCell>
                <TableCell>
                  {countsUnavailable(s) ? (
                    <span className="text-muted-foreground" aria-label="not counted">—</span>
                  ) : (
                    <Badge className={`${SEVERITY_STYLES.LOW} font-semibold text-xs font-data`}>
                      {s.finding_counts.low}
                    </Badge>
                  )}
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <ReportsDialog session={s} />
                    <Button variant="outline" size="sm" onClick={() => handleClone(s)}>Clone</Button>
                  </div>
                </TableCell>
              </TableRow>
              {expandedScanId === s.scan_id && (
                <TableRow>
                  <TableCell colSpan={10} className="bg-muted/30">
                    <ScanCoverageChip scanRunId={s.scan_id} />
                  </TableCell>
                </TableRow>
              )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      )}

      {selected.length === 2 && (
        <div className="fixed bottom-0 left-12 lg:left-60 right-0 z-20 bg-card border-t border-border px-6 py-3 flex items-center justify-between">
          <span className="text-sm text-muted-foreground">2 scans selected</span>
          <Button onClick={handleCompare}>Compare scans</Button>
        </div>
      )}
    </div>
  )
}
