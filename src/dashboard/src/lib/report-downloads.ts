// Phase 251 D-07: the one place that knows how to name, address and download a
// report artifact. Shared by the Executive page and Scan History. Downloads go
// through fetchApi (so the operator token is attached) and check `resp.ok`
// before `.blob()` — a plain <a href> to /api would save a 401/404 body as a
// "report" (T-251-24).
import { useCallback, useEffect, useRef, useState } from "react"
import { fetchApi } from "@/lib/api"

export type ReportFormatKey = "html" | "pdf" | "docx" | "cbom-json" | "cbom-xml"

export interface ReportFormatAvailability {
  available: boolean
  reason: string | null
}

export interface ReportManifest {
  scan_time: string | null
  stamp: string | null
  formats: Record<ReportFormatKey, ReportFormatAvailability>
}

export const REPORT_FORMATS: { key: ReportFormatKey; label: string; extension: string }[] = [
  { key: "html", label: "HTML", extension: "html" },
  { key: "pdf", label: "PDF", extension: "pdf" },
  { key: "docx", label: "DOCX", extension: "docx" },
  { key: "cbom-json", label: "CBOM (JSON)", extension: "cdx.json" },
  { key: "cbom-xml", label: "CBOM (XML)", extension: "cdx.xml" },
]

/** Base URL for report routes: per-scan when an id is given, else latest-across-all-scans. */
export function reportsBase(scanId: string | null | undefined): string {
  return scanId ? `/api/scans/${encodeURIComponent(scanId)}/reports` : "/api/reports/latest"
}

export function reportFileName(stamp: string | null | undefined, extension: string): string {
  return stamp ? `quirk-report-${stamp}.${extension}` : `quirk-report.${extension}`
}

/** Outcome of one download: `detail` is the server's JSON detail string, or null (network / no detail). */
export type ReportDownloadResult = { ok: true } | { ok: false; detail: string | null }

export const DOWNLOAD_NETWORK_ERROR = "Could not reach the report file. Try again."

function coerceDetail(body: unknown): string | null {
  if (body && typeof body === "object" && typeof (body as { detail?: unknown }).detail === "string") {
    return (body as { detail: string }).detail
  }
  return null
}

/**
 * Per-format in-flight tracking, blob/object-URL lifecycle (revoke after
 * 100 ms, and on unmount) and the last download error message.
 *
 * The message is scoped to the `base` it failed for: pass the current base as
 * `scope` and a message for another scan is not returned (UI review: a failure
 * for scan A must not stay on screen once scan B is selected).
 */
export function useReportBlobDownloads(scope?: string) {
  const [downloading, setDownloading] = useState<Set<string>>(new Set())
  const [failure, setFailure] = useState<{ text: string; base: string } | null>(null)
  const blobsRef = useRef<Map<string, { url: string; timer: number }>>(new Map())

  useEffect(() => {
    const blobs = blobsRef.current
    return () => {
      for (const { url, timer } of blobs.values()) {
        clearTimeout(timer)
        URL.revokeObjectURL(url)
      }
      blobs.clear()
    }
  }, [])

  const download = useCallback(
    async (base: string, fmt: ReportFormatKey, extension: string, stamp: string | null | undefined): Promise<ReportDownloadResult> => {
      setDownloading((prev) => new Set(prev).add(fmt))
      setFailure(null)
      try {
        const resp = await fetchApi(`${base}/${fmt}`)
        if (!resp.ok) {
          const body = await resp.json().catch(() => null)
          const detail = coerceDetail(body)
          setFailure({ text: detail !== null ? `Download failed: ${detail}` : DOWNLOAD_NETWORK_ERROR, base })
          return { ok: false, detail }
        }
        const blob = await resp.blob()
        const url = URL.createObjectURL(blob)
        const a = document.createElement("a")
        a.href = url
        a.download = reportFileName(stamp, extension)
        document.body.appendChild(a)
        a.click()
        document.body.removeChild(a)
        const timer = window.setTimeout(() => {
          URL.revokeObjectURL(url)
          blobsRef.current.delete(fmt)
        }, 100)
        blobsRef.current.set(fmt, { url, timer })
        return { ok: true }
      } catch {
        setFailure({ text: DOWNLOAD_NETWORK_ERROR, base })
        return { ok: false, detail: null }
      } finally {
        setDownloading((prev) => {
          const next = new Set(prev)
          next.delete(fmt)
          return next
        })
      }
    },
    [],
  )

  const message = failure && (scope === undefined || failure.base === scope) ? failure.text : null
  return { downloading, message, download }
}
