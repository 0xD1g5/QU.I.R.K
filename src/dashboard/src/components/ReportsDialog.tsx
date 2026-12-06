// Phase 251 D-06/D-07 (UI-1): per-scan Reports dialog on a Scan History row.
// The manifest is fetched when the dialog opens (never on page load, never
// cached across opens); downloads go through the shared blob helper.
import { useCallback, useEffect, useRef, useState } from "react"
import { Download, FileDown, Loader2 } from "lucide-react"
import { fetchApi } from "@/lib/api"
import { formatDateTimeShort } from "@/lib/datetime"
import {
  REPORT_FORMATS,
  reportsBase,
  useReportBlobDownloads,
  type ReportFormatKey,
  type ReportManifest,
} from "@/lib/report-downloads"
import type { ScanSession } from "@/types/api"
import { Button } from "@/components/ui/button"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"

const DEFAULT_REASON = "This report was not written for this scan."
const NOT_FOUND_REASON = "No report files were found for this scan on the server."

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; manifest: ReportManifest }
  | { kind: "not-found" }
  | { kind: "error"; status: number | null }

type RowResult = { kind: "started" } | { kind: "error"; text: string }

function isManifest(body: unknown): body is ReportManifest {
  return !!body && typeof body === "object" && typeof (body as { formats?: unknown }).formats === "object"
    && (body as { formats?: unknown }).formats !== null
}

export function ReportsDialog({ session }: { session: ScanSession }) {
  const [open, setOpen] = useState(false)
  const [state, setState] = useState<LoadState>({ kind: "loading" })
  const [results, setResults] = useState<Partial<Record<ReportFormatKey, RowResult>>>({})
  const token = useRef(0)
  const openGen = useRef(0)  // bumped on every open: drops download results from a previous session
  const isOpen = useRef(false)
  const focusAfterLoad = useRef(false)
  const titleRef = useRef<HTMLHeadingElement>(null)
  const loadingRef = useRef<HTMLDivElement>(null)
  const reloadRef = useRef<HTMLButtonElement>(null)
  const { downloading, download } = useReportBlobDownloads()

  const load = useCallback(async () => {
    const mine = ++token.current
    setState({ kind: "loading" })
    let next: LoadState
    try {
      const resp = await fetchApi(`${reportsBase(session.scan_id)}/manifest`)
      if (resp.status === 404) next = { kind: "not-found" }
      else if (!resp.ok) next = { kind: "error", status: resp.status }
      else {
        const body: unknown = await resp.json().catch(() => null)
        next = isManifest(body) ? { kind: "ready", manifest: body } : { kind: "error", status: null }
      }
    } catch {
      next = { kind: "error", status: null }
    }
    if (mine !== token.current) return  // closed, or superseded: ignore late response
    setState(next)
  }, [session.scan_id])

  function handleOpenChange(next: boolean) {
    setOpen(next)
    isOpen.current = next
    if (next) {
      openGen.current++
      setResults({})
      focusAfterLoad.current = false
      void load()
    } else {
      token.current++  // invalidate any in-flight manifest response
    }
  }

  function handleReload() {
    focusAfterLoad.current = true
    void load()
  }

  // UI-1 focus rule: if the row (and so this dialog) is removed while open, Radix has no
  // trigger to return focus to, so hand focus to the page h1 instead of letting it fall to <body>.
  useEffect(() => () => {
    if (!isOpen.current) return
    window.setTimeout(() => {
      const a = document.activeElement
      if (!a || a === document.body) document.querySelector<HTMLElement>("h1")?.focus()
    }, 0)
  }, [])

  // Reload focus rules: loading region while it runs, title on success, Reload button on failure.
  useEffect(() => {
    if (!focusAfterLoad.current) return
    if (state.kind === "loading") loadingRef.current?.focus()
    else {
      focusAfterLoad.current = false
      if (state.kind === "error") reloadRef.current?.focus()
      else titleRef.current?.focus()
    }
  }, [state])

  async function handleDownload(fmt: ReportFormatKey, label: string, extension: string, stamp: string | null) {
    const gen = openGen.current
    setResults((r) => ({ ...r, [fmt]: undefined }))
    const res = await download(reportsBase(session.scan_id), fmt, extension, stamp)
    if (gen !== openGen.current) return  // dialog was closed and reopened: stale completion
    setResults((r) => ({
      ...r,
      [fmt]: res.ok
        ? { kind: "started" }
        : {
            kind: "error",
            text: res.detail !== null
              ? `Download failed: ${res.detail}`
              : `The ${label} file could not be downloaded. Check that the dashboard API is reachable, then try again.`,
          },
    }))
  }

  const date = formatDateTimeShort(session.scanned_at)
  const idBase = `reports-${session.scan_id.replace(/[^A-Za-z0-9_-]/g, "_")}`

  function reasonFor(fmt: ReportFormatKey): { available: boolean; reason: string } {
    if (state.kind === "ready") {
      const entry = state.manifest.formats[fmt]
      return entry?.available
        ? { available: true, reason: "" }
        : { available: false, reason: entry?.reason ?? DEFAULT_REASON }
    }
    return { available: false, reason: NOT_FOUND_REASON }
  }

  const showList =
    state.kind === "not-found" || state.kind === "ready"
  const noReports =
    state.kind === "not-found" ||
    (state.kind === "ready" && REPORT_FORMATS.every((f) => !reasonFor(f.key).available))
  const stamp = state.kind === "ready" ? state.manifest.stamp : null

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" aria-label={`Reports for scan ${date}`}>
          <FileDown className="mr-1 h-4 w-4" aria-hidden="true" />
          Reports
        </Button>
      </DialogTrigger>
      <DialogContent
        className="max-w-md"
        onOpenAutoFocus={(e) => {
          e.preventDefault()
          titleRef.current?.focus()
        }}
      >
        <DialogHeader>
          <DialogTitle ref={titleRef} tabIndex={-1} className="text-base">Reports</DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            {session.target ? `Scan of ${session.target} on ${date}` : `Scan on ${date}`}
          </DialogDescription>
        </DialogHeader>

        {session.status === "running" && (
          <p className="text-sm text-muted-foreground">
            This scan is still running. Reports appear here when it finishes.
          </p>
        )}

        {state.kind === "loading" && (
          <div
            ref={loadingRef}
            role="status"
            aria-label="Loading reports"
            tabIndex={-1}
            className="space-y-2"
          >
            {REPORT_FORMATS.map((f) => <Skeleton key={f.key} className="h-9 w-full" />)}
          </div>
        )}

        {state.kind === "error" && (
          <div className="space-y-2">
            <div
              role="alert"
              className="rounded-md border border-[hsl(var(--destructive))] px-4 py-3 text-sm text-destructive"
            >
              {state.status !== null
                ? `The report list could not be loaded (HTTP ${state.status}). Select Reload Report List to try again.`
                : "The report list could not be loaded. Check that the dashboard API is reachable, then select Reload Report List."}
            </div>
            <Button ref={reloadRef} variant="outline" size="sm" onClick={handleReload}>
              Reload Report List
            </Button>
          </div>
        )}

        {showList && (
          <>
            {noReports && (
              <p className="text-sm">
                This scan has no report files. The reason is shown next to each format.
              </p>
            )}
            <ul>
              {REPORT_FORMATS.map((f) => {
                const { available, reason } = reasonFor(f.key)
                const reasonId = `${idBase}-${f.key}-reason`
                const result = results[f.key]
                const busy = downloading.has(f.key)
                return (
                  <li key={f.key} className="border-b border-border py-2 last:border-b-0">
                    <div className="flex items-center justify-between gap-4">
                      <div>
                        <span className="text-sm">{f.label}</span>
                        {!available && (
                          <p id={reasonId} className="mt-1 text-xs text-muted-foreground">{reason}</p>
                        )}
                      </div>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={!available}
                        aria-disabled={busy ? true : undefined}
                        aria-describedby={!available ? reasonId : undefined}
                        onClick={() => {
                          // aria-disabled (not disabled) keeps focus on the button while it downloads.
                          if (busy) return
                          void handleDownload(f.key, f.label, f.extension, stamp)
                        }}
                      >
                        {busy ? (
                          <>
                            <Loader2 className="mr-1 h-4 w-4 animate-spin" aria-hidden="true" />
                            Downloading...
                          </>
                        ) : (
                          <>
                            <Download className="mr-1 h-4 w-4" aria-hidden="true" />
                            {`Download ${f.label}`}
                          </>
                        )}
                      </Button>
                    </div>
                    {result?.kind === "started" && (
                      <p role="status" className="mt-1 text-xs text-muted-foreground">Download started.</p>
                    )}
                    {result?.kind === "error" && (
                      <p role="alert" className="mt-1 text-sm text-destructive">{result.text}</p>
                    )}
                  </li>
                )
              })}
            </ul>
          </>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => handleOpenChange(false)}>Close Reports</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
