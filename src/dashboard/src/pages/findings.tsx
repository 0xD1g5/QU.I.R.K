import { useState, useMemo, useRef, useCallback } from "react"
import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  flexRender,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table"
import { useScanData } from "@/hooks/useScanData"
import type { FindingItem } from "@/types/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table"
import { FindingsSkeleton } from "./findings.skeleton"
import { Link } from "react-router-dom"
import { EmptyStateCard } from "@/components/EmptyStateCard"
import { StorylineSections } from "@/components/FindingStorylineSections"
import { useFindingStoryline } from "@/hooks/useFindingStoryline"
import { ALL_OPTION, PROTOCOL_GROUPS, SOURCE_LABELS, matchesProtocolFilter } from "@/lib/finding-protocols"

const SEVERITY_STYLES: Record<string, string> = {
  CRITICAL: "bg-[hsl(var(--status-critical))] text-white",
  HIGH: "bg-[hsl(var(--risk-badge-high))] text-[hsl(var(--risk-badge-high-foreground))]",
  MEDIUM: "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  LOW: "bg-[hsl(var(--chart-tls))] text-[hsl(var(--chart-tls-foreground))]",
  INFO: "bg-[hsl(var(--status-neutral))] text-white",
}

// Phase 279 plan 05 (D-08, D-14): the badge comes from the class the server sends, never from the
// sentence. The class word is read against this fixed list, so a pushed or future value cannot pick
// a style. The word is on the badge, so colour is never the only signal.
const RISK_CLASS_STYLES: Record<string, string> = {
  "Vulnerable": "bg-[hsl(var(--status-critical))] text-white",
  "At Risk": "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  "Safe": "bg-[hsl(var(--status-safe-deep))] text-white",
}

/** Sort rank: Vulnerable, At Risk, Safe, then no class. */
const RISK_CLASS_RANK: Record<string, number> = { "Vulnerable": 0, "At Risk": 1, "Safe": 2 }

/** The class word when it is one of the three known words, else "" (no class). */
function knownRiskClass(f: FindingItem): string {
  const c = f.quantum_risk_class
  return typeof c === "string" && Object.prototype.hasOwnProperty.call(RISK_CLASS_STYLES, c) ? c : ""
}

/** Source label for the table; an unknown code shows as sent, a blank one as "Not recorded" (D-32). */
function sourceLabel(f: FindingItem): string {
  const code = typeof f.source === "string" ? f.source.trim() : ""
  if (code === "") return "Not recorded"
  return Object.prototype.hasOwnProperty.call(SOURCE_LABELS, code) ? SOURCE_LABELS[code] : code
}

function RiskClassBadge({ riskClass }: { riskClass: string }) {
  return <Badge className={`${RISK_CLASS_STYLES[riskClass]} text-xs`}>{riskClass}</Badge>
}

/** One sentence for a screen reader: how many findings the filters leave (U-04). Empty while nothing filters. */
function resultAnnouncement(filtered: boolean, count: number): string {
  if (!filtered) return ""
  if (count === 0) return "No findings match the filters."
  if (count === 1) return "1 finding matches the filters."
  return `${count} findings match the filters.`
}

export function FindingsPage() {
  const { data, loading, error } = useScanData()
  const [sorting, setSorting] = useState<SortingState>([{ id: "severity", desc: false }])
  const [globalFilter, setGlobalFilter] = useState("")
  const [severityFilter, setSeverityFilter] = useState("ALL")
  const [protocolFilter, setProtocolFilter] = useState(ALL_OPTION.value)
  const [segmentFilter, setSegmentFilter] = useState("all")
  const [selectedFinding, setSelectedFinding] = useState<FindingItem | null>(null)

  // Phase 202-06 / F1-F7 focus contract. TanStack row ids default to the
  // row's index in `findings`, which stays stable across a render (data
  // order is only re-derived from filters, not shuffled), so a Map keyed by
  // `row.id` is a safe per-row registry of each row's Storyline trigger
  // button. `triggerRefs`, `registerTrigger`, and `openStoryline` are all
  // stable references (useRef / useCallback with empty deps), so including
  // them in the memoized `columns` array's deps below does not defeat
  // TanStack's referential-stability requirement (D-25/IN-03) — the array
  // identity still only changes once, on mount.
  const triggerRefs = useRef<Map<string, HTMLButtonElement>>(new Map())

  const registerTrigger = useCallback((rowId: string, el: HTMLButtonElement | null) => {
    if (el) {
      triggerRefs.current.set(rowId, el)
    } else {
      triggerRefs.current.delete(rowId)
    }
  }, [])

  // F6: which trigger button to restore focus to when the Sheet closes.
  // Set on every open (both F2's row click and a direct trigger click) and
  // read back in the SheetContent's onCloseAutoFocus below.
  const lastTriggerRef = useRef<HTMLButtonElement | null>(null)

  // F2/F6: a row-click (or trigger-click) open must focus that row's own
  // Storyline button BEFORE setting open state, because the Sheet is
  // state-controlled (no SheetTrigger) — Radix's FocusScope would otherwise
  // restore focus to whatever was focused pre-open (`<body>` for a mouse
  // click on a non-focusable row), not the row's trigger. Belt-and-braces
  // with the explicit onCloseAutoFocus restore below: Radix's own default
  // onCloseAutoFocus handler (DialogContentModal) unconditionally calls
  // event.preventDefault() and tries context.triggerRef.current?.focus() —
  // which is null with no <SheetTrigger>, so without our own
  // onCloseAutoFocus handler, focus is silently dropped to <body> on close
  // rather than falling back to FocusScope's own previously-focused-element
  // restoration (that fallback path is unreachable once defaultPrevented is
  // true).
  const openStoryline = useCallback((finding: FindingItem, rowId: string) => {
    const trigger = triggerRefs.current.get(rowId) ?? null
    lastTriggerRef.current = trigger
    trigger?.focus()
    setSelectedFinding(finding)
  }, [])

  // Derive sorted, deduped list of segments from findings
  const distinctSegments = useMemo(() => {
    if (!data?.findings) return []
    const segs = data.findings
      .map((f) => f.segment)
      .filter((s): s is string => typeof s === "string" && s.length > 0)
    return Array.from(new Set(segs)).sort()
  }, [data])

  const findings = useMemo(() => {
    if (!data?.findings) return []
    let filtered = data.findings
    if (severityFilter !== "ALL") {
      filtered = filtered.filter((f) => f.severity === severityFilter)
    }
    if (protocolFilter !== ALL_OPTION.value) {
      filtered = filtered.filter((f) => matchesProtocolFilter(f.protocol, protocolFilter))
    }
    if (segmentFilter !== "all") {
      filtered = filtered.filter((f) => f.segment === segmentFilter)
    }
    return filtered
  }, [data, severityFilter, protocolFilter, segmentFilter])

  const {
    data: storylineData,
    loading: storylineLoading,
    error: storylineError,
    retry: retryStoryline,
  } = useFindingStoryline(selectedFinding)

  // D-25 (IN-03): memoize columns for stable reference identity across renders
  // (TanStack Table relies on referential stability of the columns array).
  // Cells only close over `row.original` / module-level constants — empty deps.
  const columns = useMemo<ColumnDef<FindingItem>[]>(() => [
    {
      accessorKey: "severity",
      header: "Severity",
      cell: ({ row }) => (
        <Badge className={`${SEVERITY_STYLES[row.original.severity] ?? ""} font-semibold text-xs`}>
          {row.original.severity}
        </Badge>
      ),
    },
    { accessorKey: "host", header: "Host" },
    { accessorKey: "port", header: "Port" },
    { accessorKey: "title", header: "Title" },
    { accessorKey: "protocol", header: "Protocol" },
    {
      // Search and sort see the class word ("" for none), never the sentence.
      id: "quantum_risk",
      header: "Quantum Risk",
      accessorFn: (f) => knownRiskClass(f),
      sortingFn: (a, b) =>
        (RISK_CLASS_RANK[knownRiskClass(a.original)] ?? 3) - (RISK_CLASS_RANK[knownRiskClass(b.original)] ?? 3),
      cell: ({ row }) => {
        const cls = knownRiskClass(row.original)
        if (!cls) {
          return (
            <>
              <span aria-hidden="true" className="text-muted-foreground">—</span>
              <span className="sr-only">No class</span>
            </>
          )
        }
        return <RiskClassBadge riskClass={cls} />
      },
    },
    // Search and sort use the label, not the code.
    { id: "source", header: "Source", accessorFn: (f) => sourceLabel(f) },
    {
      id: "storyline",
      header: "Storyline",
      cell: ({ row }) => {
        const finding = row.original
        const label = `${finding.title} at ${finding.host}:${finding.port}`
        return (
          <Button
            ref={(el) => registerTrigger(row.id, el)}
            variant="ghost"
            size="sm"
            aria-haspopup="dialog"
            aria-label={`Open storyline for ${label}`}
            onClick={(e) => {
              e.stopPropagation()
              openStoryline(finding, row.id)
            }}
          >
            Storyline
          </Button>
        )
      },
    },
  ], [registerTrigger, openStoryline])

  // eslint-disable-next-line react-hooks/incompatible-library -- TanStack Table returns non-memoizable functions; known React Compiler limitation
  const table = useReactTable({
    data: findings,
    columns,
    state: { sorting, globalFilter },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 25 } },
  })

  if (loading) return <FindingsSkeleton />
  if (error) return <p className="text-muted-foreground text-sm">{error}</p>

  if (!data?.findings?.length) {
    return (
      <EmptyStateCard emptyFor="scan-latest" message={<>No findings recorded in this scan — run a scan first: open <Link to="/scan/new" className="underline">New Scan</Link> in the dashboard, or run <code>quirk --config FILE</code> from a terminal. Results will appear here automatically.</>} />
    )
  }

  return (
    <div className="space-y-4">
      <h1 style={{ fontSize: 20, fontWeight: 600 }}>Findings</h1>
      <div className="flex flex-wrap gap-3 items-center">
        <Select value={severityFilter} onValueChange={setSeverityFilter}>
          <SelectTrigger className="w-40" aria-label="Filter by severity">
            <SelectValue placeholder="Severity" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Severities</SelectItem>
            {["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].map((s) => (
              <SelectItem key={s} value={s}>{s}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={protocolFilter} onValueChange={setProtocolFilter}>
          <SelectTrigger className="w-52" aria-label="Filter by protocol">
            <SelectValue placeholder="Protocol" />
          </SelectTrigger>
          <SelectContent className="max-h-[min(24rem,var(--radix-select-content-available-height))]">
            <SelectItem value={ALL_OPTION.value}>{ALL_OPTION.label}</SelectItem>
            {PROTOCOL_GROUPS.map((group) => (
              <SelectGroup key={group.heading}>
                <SelectLabel className="text-xs">{group.heading}</SelectLabel>
                {group.options.map((option) => (
                  <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                ))}
              </SelectGroup>
            ))}
          </SelectContent>
        </Select>
        <Select value={segmentFilter} onValueChange={setSegmentFilter}>
          <SelectTrigger className="w-40 h-8 text-sm" aria-label="Filter by segment">
            <SelectValue placeholder="All segments" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All segments</SelectItem>
            {distinctSegments.map((seg) => (
              <SelectItem key={seg} value={seg}>{seg}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Input
          placeholder="Search title or host..."
          value={globalFilter}
          onChange={(e) => setGlobalFilter(e.target.value)}
          className="max-w-xs"
          aria-label="Search findings"
        />
      </div>
      {/* U-04: the selects change the table without moving focus, so the count is announced. */}
      <p className="sr-only" role="status" aria-live="polite">
        {resultAnnouncement(
          severityFilter !== "ALL" || protocolFilter !== ALL_OPTION.value || segmentFilter !== "all" || globalFilter !== "",
          table.getFilteredRowModel().rows.length,
        )}
      </p>

      <div className="rounded-md border border-border">
        <Table>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id}>
                {hg.headers.map((h) => (
                  <TableHead
                    key={h.id}
                    scope="col"
                    aria-sort={h.column.getIsSorted() === "asc" ? "ascending" : h.column.getIsSorted() === "desc" ? "descending" : "none"}
                    className="cursor-pointer select-none text-xs font-semibold"
                    onClick={h.column.getToggleSortingHandler()}
                  >
                    {flexRender(h.column.columnDef.header, h.getContext())}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.length === 0 && (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={columns.length} className="py-6 text-center text-sm text-muted-foreground">
                  {/* D-37: the second sentence is about a protocol, so only a selected protocol gets it. */}
                  No findings match the filters.
                  {protocolFilter !== ALL_OPTION.value && " A protocol with no findings may not have been scanned."}
                </TableCell>
              </TableRow>
            )}
            {table.getRowModel().rows.map((row) => (
              <TableRow
                key={row.id}
                className="cursor-pointer hover:bg-accent/5"
                onClick={() => {
                  openStoryline(row.original, row.id)
                }}
              >
                {row.getVisibleCells().map((cell) => (
                  <TableCell key={cell.id} className="text-sm py-2">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {/* Pagination controls */}
      {table.getPageCount() > 1 && (
        <div className="flex items-center justify-between text-sm text-muted-foreground mt-2">
          <span>Page {table.getState().pagination.pageIndex + 1} of {table.getPageCount()}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>Previous</Button>
            <Button variant="outline" size="sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>Next</Button>
          </div>
        </div>
      )}

      {/* Finding detail Sheet */}
      <Sheet open={!!selectedFinding} onOpenChange={(open) => !open && setSelectedFinding(null)}>
        <SheetContent
          className="w-full sm:w-[480px] sm:max-w-[480px] flex flex-col"
          onCloseAutoFocus={(e) => {
            e.preventDefault()
            lastTriggerRef.current?.focus()
          }}
        >
          {selectedFinding && (
            <>
              <SheetHeader>
                <SheetTitle className="text-base">{selectedFinding.title}</SheetTitle>
                <SheetDescription>
                  {selectedFinding.host}:{selectedFinding.port}
                  {selectedFinding.protocol ? ` — ${selectedFinding.protocol}` : ""}
                </SheetDescription>
              </SheetHeader>
              {/* tabIndex={0} is required, not decorative: this is a real scrolling
                  container (overflow-y-auto), and axe's scrollable-region-focusable
                  (serious, WCAG 2.1.1/2.1.3) fires without it — a keyboard user could
                  not scroll the drawer body independently of the page. Caught by
                  202-07's own a11y capture against this exact div. The shared shadcn
                  Table wrapper (components/ui/table.tsx:9) now handles this rule
                  itself via conditional tabIndex/role, applied only while it overflows
                  (Phase 219, KBD-01) — no cross-component pass needed there anymore.
                  This drawer div keeps its own unconditional tabIndex={0} because it
                  is always a scroll container, not a table wrapper. */}
              <div tabIndex={0} className="mt-4 flex-1 overflow-y-auto min-h-0 space-y-4 text-sm">
                <div className="flex gap-2 items-center">
                  <Badge className={`${SEVERITY_STYLES[selectedFinding.severity] ?? ""} text-xs`}>
                    {selectedFinding.severity}
                  </Badge>
                  <span className="text-muted-foreground">{selectedFinding.host}:{selectedFinding.port}</span>
                </div>
                {selectedFinding.description && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Description</p>
                    <p className="text-foreground">{selectedFinding.description}</p>
                  </div>
                )}
                {selectedFinding.remediation && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Remediation</p>
                    <p className="text-foreground">{selectedFinding.remediation}</p>
                  </div>
                )}
                {(knownRiskClass(selectedFinding) !== "" || (selectedFinding.quantum_risk ?? "").trim() !== "") && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Quantum Context</p>
                    {knownRiskClass(selectedFinding) !== "" && <RiskClassBadge riskClass={knownRiskClass(selectedFinding)} />}
                    {(selectedFinding.quantum_risk ?? "").trim() !== "" &&
                      (selectedFinding.quantum_risk ?? "").trim().toLowerCase() !== knownRiskClass(selectedFinding).toLowerCase() && (
                        <p className="text-foreground mt-1">{selectedFinding.quantum_risk}</p>
                      )}
                  </div>
                )}
                <StorylineSections
                  data={storylineData}
                  loading={storylineLoading}
                  error={storylineError}
                  onRetry={retryStoryline}
                />
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  )
}
