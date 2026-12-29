import { useState, useMemo } from "react"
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
import { emptyStateFor } from "@/lib/coverage-reason"
import { identityCardStatus } from "@/lib/identity-status"
import type { IdentityFinding } from "@/types/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table"
import { IdentitySkeleton } from "./identity.skeleton"
import { EmptyStateCard } from "@/components/EmptyStateCard"

const SEVERITY_STYLES: Record<string, string> = {
  CRITICAL: "bg-[hsl(var(--status-critical))] text-white",
  HIGH: "bg-[hsl(var(--risk-badge-high))] text-[hsl(var(--risk-badge-high-foreground))]",
  MEDIUM: "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  LOW: "bg-[hsl(var(--chart-tls))] text-[hsl(var(--chart-tls-foreground))]",
  INFO: "bg-[hsl(var(--status-neutral))] text-white",
}

const PROTOCOLS = ["KERBEROS", "SAML", "JWT", "DNSSEC", "SMIME", "ADCS"] as const

// C-WR-08: the scan_phase_records row behind each protocol card (JWT added by Phase 238 D-06).
const PROTOCOL_PHASES: Record<string, string> = {
  KERBEROS: "kerberos_scanning",
  SAML: "saml_scanning",
  JWT: "jwt_scanning",
  DNSSEC: "dnssec_scanning",
  SMIME: "smime_scanning",
  ADCS: "adcs_scanning",
}

// The label and note rules live in lib/identity-status.ts (Phase 279 DASH-17). The label is
// always text, so colour is never the only signal: Needs Review and Incomplete share the warning
// pair and differ by word and note. No opacity on a label (UI-SPEC S1). Typed Record<string, string>
// on purpose: tests/a11y/badge-map-extractor.mjs discovers badge maps by that declaration.
const STATUS_BADGE_STYLES: Record<string, string> = {
  "Critical": "bg-[hsl(var(--status-critical))] text-white",
  "At Risk": "bg-[hsl(var(--risk-badge-high))] text-[hsl(var(--risk-badge-high-foreground))]",
  "Needs Review": "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  "Low Risk": "bg-[hsl(var(--chart-tls))] text-[hsl(var(--chart-tls-foreground))]",
  "Incomplete": "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  "Info only": "bg-[hsl(var(--status-neutral))] text-white",
  "Not Scanned": "bg-[hsl(var(--status-neutral))] text-white",
  "Ran": "bg-[hsl(var(--status-neutral))] text-white",
  "Skipped": "bg-[hsl(var(--status-neutral))] text-white",
  "Failed": "bg-[hsl(var(--status-critical))] text-white",
}

const PROTOCOL_LABELS: Record<string, string> = {
  KERBEROS: "Kerberos",
  SAML: "SAML/OIDC",
  JWT: "JWT/JWKS",
  DNSSEC: "DNSSEC",
  SMIME: "S/MIME",
  ADCS: "AD CS",
}

export function IdentityPage() {
  const { data, loading, error } = useScanData()
  const [sorting, setSorting] = useState<SortingState>([{ id: "severity", desc: false }])
  const [globalFilter, setGlobalFilter] = useState("")
  const [selectedFinding, setSelectedFinding] = useState<IdentityFinding | null>(null)

  const identityFindings = useMemo(() => {
    return data?.identity_findings ?? []
  }, [data])

  // D-25 (IN-03): memoize columns for stable reference identity across renders
  // (TanStack Table relies on referential stability of the columns array).
  // Cells only close over `row.original` / module-level constants — empty deps.
  const columns = useMemo<ColumnDef<IdentityFinding>[]>(() => [
    {
      accessorKey: "severity",
      header: "Severity",
      cell: ({ row }) => (
        <Badge className={`${SEVERITY_STYLES[row.original.severity] ?? ""} font-semibold text-xs`}>
          {row.original.severity}
        </Badge>
      ),
    },
    { accessorKey: "protocol", header: "Protocol" },
    { accessorKey: "host", header: "Host" },
    { accessorKey: "port", header: "Port" },
    { accessorKey: "title", header: "Title" },
    { accessorKey: "algorithm", header: "Algorithm" },
  ], [])

  // eslint-disable-next-line react-hooks/incompatible-library -- TanStack Table returns non-memoizable functions; known React Compiler limitation
  const table = useReactTable({
    data: identityFindings,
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

  if (loading) return <IdentitySkeleton />
  if (error) return <p className="text-muted-foreground text-sm">{error}</p>

  // Phase 279 D-17: a missing field (an older payload) is read as an empty list.
  const identityChecks = data?.identity_checks ?? []
  const cards = PROTOCOLS.map((proto) => {
    const phase = data?.coverage?.recorded
      ? data.coverage.phases.find((ph) => ph.phase_name === PROTOCOL_PHASES[proto])
      : undefined
    const incomplete = identityChecks
      .filter((c) => c.protocol === proto)
      .reduce((n, c) => n + c.incomplete_count, 0)
    const severities = identityFindings.filter((f) => f.protocol === proto).map((f) => f.severity)
    return { proto, status: identityCardStatus(severities, incomplete, phase) }
  })
  // U-03: with no findings, name the cards that read Incomplete before the phase text.
  const incompleteTitles = cards.filter((c) => c.status.label === "Incomplete").map((c) => PROTOCOL_LABELS[c.proto])
  const emptyPrefix = incompleteTitles.length > 0
    ? `Some checks were not completed (${incompleteTitles.join(", ")}), so their result is not known. `
    : ""

  return (
    <div className="space-y-6">
      <h1 style={{ fontSize: 20, fontWeight: 600 }}>Identity Protocols</h1>

      {/* Per-protocol summary cards (D-10; six cards since Phase 256 D-10) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
        {cards.map(({ proto, status }) => {
          return (
            <Card key={proto}>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  {PROTOCOL_LABELS[proto]}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center justify-between">
                  <span className="text-2xl font-bold">{status.count}</span>
                  <Badge className={`${STATUS_BADGE_STYLES[status.label] ?? ""} text-xs`}>
                    {status.label}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  {status.count === 1 ? "finding" : "findings"}
                </p>
                {status.note && (
                  <p className="text-xs text-muted-foreground mt-1">{status.note}</p>
                )}
              </CardContent>
            </Card>
          )
        })}
      </div>

      {/* Identity findings table (D-11) */}
      {identityFindings.length === 0 ? (
        <EmptyStateCard emptyFor="scan-latest" message={emptyPrefix + emptyStateFor(data?.coverage, ["kerberos_scanning", "saml_scanning", "jwt_scanning", "dnssec_scanning", "smime_scanning", "adcs_scanning"], "No identity protocol findings in this scan — enable Kerberos, SAML, JWT, DNSSEC, S/MIME or AD CS scanners in config.yaml and run a scan.")} />
      ) : (
        <>
          <div className="flex gap-3 items-center">
            <Input
              placeholder="Search identity findings..."
              value={globalFilter}
              onChange={(e) => setGlobalFilter(e.target.value)}
              className="max-w-xs"
              aria-label="Search identity findings"
            />
          </div>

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
                {table.getRowModel().rows.map((row) => (
                  <TableRow
                    key={row.id}
                    className="cursor-pointer hover:bg-accent/5"
                    onClick={() => setSelectedFinding(row.original)}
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
        </>
      )}

      {/* Finding detail Sheet (same pattern as findings.tsx) */}
      <Sheet open={!!selectedFinding} onOpenChange={(open) => !open && setSelectedFinding(null)}>
        <SheetContent style={{ width: 480 }}>
          {selectedFinding && (
            <>
              <SheetHeader>
                <SheetTitle className="text-base">{selectedFinding.title}</SheetTitle>
              </SheetHeader>
              <div className="mt-4 space-y-3 text-sm">
                <div className="flex gap-2 items-center">
                  <Badge className={`${SEVERITY_STYLES[selectedFinding.severity] ?? ""} text-xs`}>
                    {selectedFinding.severity}
                  </Badge>
                  <span className="text-muted-foreground">{selectedFinding.host}:{selectedFinding.port}</span>
                </div>
                <div>
                  <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Protocol</p>
                  <p className="text-foreground">{selectedFinding.protocol}</p>
                </div>
                <div>
                  <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Algorithm</p>
                  <p className="text-foreground font-mono">{selectedFinding.algorithm}</p>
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
                {selectedFinding.quantum_risk && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground uppercase mb-1">Quantum Risk</p>
                    <p className="text-foreground">{selectedFinding.quantum_risk}</p>
                  </div>
                )}
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  )
}
