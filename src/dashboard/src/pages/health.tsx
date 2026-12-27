import { useEffect, useRef } from "react"
import { Loader2, RefreshCw } from "lucide-react"
import { formatDateTimeShort } from "@/lib/datetime"
import { useDoctor } from "@/hooks/useDoctor"
import type { DoctorCheck } from "@/types/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { EmptyStateCard } from "@/components/EmptyStateCard"
import { HealthStatusBadge } from "@/components/HealthStatusBadge"

// Phase 251 Plan 09 (GUIFIRST-02; D-15, UI-3). Not routed here: 251-10 adds route + sidebar.

const EMPTY_COPY =
  "The server returned no checks. Update the dashboard server, then select Run Health Check Again."

function loadErrorCopy(status: number | null): string {
  return status
    ? `The health check could not be run (HTTP ${status}). Check that the dashboard API is reachable, then select Run Health Check Again.`
    : "The health check could not be run. Check that the dashboard API is reachable, then select Run Health Check Again."
}

function summarize(checks: DoctorCheck[]): { title: string; body: string } {
  const fails = checks.filter((c) => c.status === "fail").length
  const warns = checks.filter((c) => c.status === "warn").length
  if (fails > 0) {
    return {
      title: `${fails} check${fails !== 1 ? "s" : ""} failed`,
      body: "Fix the failed checks below. Scans may not run correctly until they pass.",
    }
  }
  if (warns > 0) {
    return {
      title: `Ready, with ${warns} warning${warns !== 1 ? "s" : ""}`,
      body: "Scans run. The areas these warnings name may read Not assessed in reports.",
    }
  }
  return { title: "All checks passed", body: "This server is ready to scan." }
}

function HealthSkeleton() {
  return (
    <div role="status" aria-label="Running health checks" className="space-y-6">
      <Skeleton className="h-24 w-full" />
      <div className="space-y-2">
        {Array.from({ length: 10 }).map((_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    </div>
  )
}

export function HealthCheckPage() {
  const { data, loading, running, error, refreshFailed, refreshStatus, errorSeq, refetch } = useDoctor()
  const buttonRef = useRef<HTMLButtonElement>(null)
  const bannerRef = useRef<HTMLDivElement>(null)
  const rerunRequested = useRef(false)
  const rerunStarted = useRef(false)

  // UI-3 focus: after a re-run, success or error, return to the button; after a failed
  // re-run, to the banner. Never on first load.
  useEffect(() => {
    // Arm only once the re-run is seen running: the first load's effect can still be pending when
    // the button is clicked, and must not count as the end of the re-run.
    if (running) {
      rerunStarted.current = rerunRequested.current
      return
    }
    if (rerunStarted.current) {
      rerunStarted.current = false
      rerunRequested.current = false
      if (refreshFailed) bannerRef.current?.focus()
      else buttonRef.current?.focus()
    }
  }, [running, refreshFailed])

  function rerun() {
    rerunRequested.current = true
    refetch()
  }

  const summary = data && data.checks.length > 0 ? summarize(data.checks) : null

  return (
    <div className="space-y-4 max-w-4xl">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold" tabIndex={-1}>
            Health Check
          </h1>
          <p className="text-sm text-muted-foreground">
            Checks this dashboard server&apos;s Python, scanner tools, compliance data, database,
            configuration and network. These are the same checks as{" "}
            <span className="font-mono">quirk doctor</span>.
          </p>
        </div>
        <Button ref={buttonRef} variant="default" disabled={running} onClick={rerun}>
          {running ? (
            <>
              <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden="true" />
              Running Checks...
            </>
          ) : (
            <>
              <RefreshCw className="h-4 w-4 mr-2" aria-hidden="true" />
              Run Health Check Again
            </>
          )}
        </Button>
      </div>

      {refreshFailed && data && (
        <div
          ref={bannerRef}
          role="alert"
          tabIndex={-1}
          className="rounded-md border border-[hsl(var(--destructive))] px-4 py-3 text-sm text-destructive"
        >
          {refreshStatus
            ? `The health check could not be run again (HTTP ${refreshStatus}). The results below are from ${formatDateTimeShort(data.checked_at)}.`
            : `The health check could not be run again. The results below are from ${formatDateTimeShort(data.checked_at)}.`}
        </div>
      )}

      {loading ? (
        <HealthSkeleton />
      ) : error || !data ? (
        <EmptyStateCard key={errorSeq} tone="error" message={loadErrorCopy(error?.status ?? null)} />
      ) : data.checks.length === 0 ? (
        <EmptyStateCard emptyFor="doctor" message={EMPTY_COPY} />
      ) : (
        <>
          <Card className="p-4" role="status" aria-live="polite">
            <h2 className="text-base font-semibold">{summary?.title}</h2>
            <p className="text-sm text-muted-foreground mt-1">{summary?.body}</p>
            <p className="text-xs text-muted-foreground mt-2">
              Checked at {formatDateTimeShort(data.checked_at)}
            </p>
          </Card>
          <Card>
            <Table aria-busy={running ? "true" : undefined}>
              <TableHeader>
                <TableRow>
                  <TableHead>Check</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.checks.map((c) => (
                  <TableRow key={c.name}>
                    <TableCell className="text-sm">
                      {c.name}
                      {c.informational && (
                        <Badge variant="outline" className="text-xs ml-2">
                          Informational
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      <HealthStatusBadge status={c.status} />
                    </TableCell>
                    <TableCell className="text-sm break-words whitespace-normal">
                      {c.detail}
                      {c.remediation && (
                        <p className="text-xs text-muted-foreground mt-1">Fix: {c.remediation}</p>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
        </>
      )}
    </div>
  )
}
