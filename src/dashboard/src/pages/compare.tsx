import { useSearchParams, useNavigate } from "react-router-dom"
import { TrendingUp, TrendingDown, AlertTriangle } from "lucide-react"
import { useCompareData } from "@/hooks/useCompareData"
import { formatDateTimeShort } from "@/lib/datetime"
import { PageSpinner } from "@/components/PageSpinner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table"
import type { CompareFinding, CompareEndpoint } from "@/types/api"
import { LifecycleEventList } from "@/components/LifecycleEventList"
import { CalibrationNote } from "@/components/CalibrationNote"
import { COMPARE_FLEET_DRIFT_HEADING } from "@/pages/hardware-fleet-strings"
import {
  compareProvisionalText,
  compareProvisionalEmpty,
  type CompareSideStatus,
} from "@/lib/compare-provisional"

const SEVERITY_STYLES: Record<string, string> = {
  CRITICAL: "bg-[hsl(var(--status-critical))] text-white",
  HIGH: "bg-[hsl(var(--risk-badge-high))] text-[hsl(var(--risk-badge-high-foreground))]",
  MEDIUM: "bg-[hsl(var(--status-warning))] text-[hsl(var(--status-warning-foreground))]",
  LOW: "bg-[hsl(var(--chart-tls))] text-[hsl(var(--chart-tls-foreground))]",
  INFO: "bg-[hsl(var(--status-neutral))] text-white",
}

const PILLAR_LABELS: Record<string, string> = {
  hygiene: "Hygiene",
  modern_tls: "Modern TLS",
  identity_trust: "Identity Trust",
  agility_signals: "Agility",
  data_at_rest: "Data at Rest",
  data_in_motion: "Data in Motion",
}

function FindingRow({ finding }: { finding: CompareFinding }) {
  return (
    <TableRow>
      <TableCell>
        <Badge className={`${SEVERITY_STYLES[finding.severity] ?? ""} font-semibold text-xs`}>
          {finding.severity}
        </Badge>
      </TableCell>
      <TableCell className="text-sm">{finding.host}</TableCell>
      <TableCell className="text-sm font-data text-muted-foreground">{finding.port ?? "—"}</TableCell>
      <TableCell className="text-sm text-muted-foreground">{finding.protocol ?? "—"}</TableCell>
      <TableCell className="text-sm">
        {finding.title ?? finding.description ?? "—"}
        {finding.title && finding.description && finding.description !== finding.title && (
          <span className="block text-xs text-muted-foreground">{finding.description}</span>
        )}
        {finding.instance && (
          <span className="block text-xs text-muted-foreground" data-finding-instance="">
            Instance: <span className="font-data break-all">{finding.instance}</span>
          </span>
        )}
      </TableCell>
    </TableRow>
  )
}

function EndpointRow({ ep }: { ep: CompareEndpoint | string }) {
  if (typeof ep === "string") {
    return (
      <TableRow>
        <TableCell className="text-sm">{ep}</TableCell>
        <TableCell className="text-sm text-muted-foreground">—</TableCell>
      </TableRow>
    )
  }
  return (
    <TableRow>
      <TableCell className="text-sm">{ep.host}</TableCell>
      <TableCell className="text-sm text-muted-foreground">{ep.reason ?? "—"}</TableCell>
    </TableRow>
  )
}

/** Phase 268 D-09: History's byte-identical status badges for a non-complete side. */
function StatusBadge({ status }: { status: CompareSideStatus }) {
  return status === "running" ? (
    <Badge variant="outline" aria-label="status: Running">Running</Badge>
  ) : (
    <Badge aria-label="status: Incomplete" className="bg-[hsl(var(--status-neutral))] text-white text-xs">Incomplete</Badge>
  )
}

const Withheld = () => (
  <span className="text-muted-foreground" aria-label="withheld">—</span>
)

/** Count slot of a section heading: the number, or the provisional caption. */
const HeadingCount = ({ provisional, n }: { provisional: boolean; n: number }) =>
  provisional ? (
    <span className="font-normal text-muted-foreground">(provisional)</span>
  ) : (
    <>({n})</>
  )

/** R-11: composite row key with an occurrence counter for exact duplicates. */
function compositeKeys(parts: string[]): string[] {
  const seen = new Map<string, number>()
  return parts.map((k) => {
    const n = seen.get(k) ?? 0
    seen.set(k, n + 1)
    // IN-03: NUL cannot appear in a host/title/instance, so the suffix cannot collide with a real key.
    return n === 0 ? k : `${k}\u0000${n}`
  })
}

const findingKeys = (fs: CompareFinding[]) =>
  compositeKeys(fs.map((f) => `${f.host}|${f.port ?? ""}|${f.title ?? ""}|${f.instance ?? ""}`))

const endpointKeys = (eps: (CompareEndpoint | string)[]) =>
  compositeKeys(
    eps.map((ep) =>
      typeof ep === "string" ? ep : `${ep.host}|${ep.reason ?? ""}`,
    ),
  )

const EmptyCompareState = () => (
  <Card>
    <CardContent className="py-8 text-sm text-foreground/70 text-center">
      Select two scans from Scan History to compare them.
    </CardContent>
  </Card>
)

export function ComparePage() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const scanA = searchParams.get("a")
  const scanB = searchParams.get("b")
  const { data, loading, error } = useCompareData(scanA, scanB)

  if (!scanA || !scanB) return <EmptyCompareState />

  if (loading) return <PageSpinner ariaLabel="Loading comparison" />

  if (error) {
    const copy =
      error.includes("same") || error.includes("itself")
        ? "These are the same scan. Select two different scans to compare."
        : "Could not load comparison. Both scans must exist and the server must be reachable."
    return (
      <Card>
        <CardContent className="py-6 text-sm text-destructive">{copy}</CardContent>
      </Card>
    )
  }

  if (!data) return <EmptyCompareState />

  const delta = data.score_delta
  const totalFindings = data.added_findings.length + data.removed_findings.length
  const totalEndpoints =
    data.changed_endpoints.length + data.endpoints_only_in_a.length + data.endpoints_only_in_b.length

  // Phase 268 D-08/D-09: a missing status reads as complete.
  const statusA: CompareSideStatus = data.scan_a.status ?? "complete"
  const statusB: CompareSideStatus = data.scan_b.status ?? "complete"
  const provisionalText = compareProvisionalText(statusA, statusB)
  const prov = provisionalText !== null
  const suffix = provisionalText?.emptySuffix ?? ""
  const addedKeys = findingKeys(data.added_findings)
  const removedKeys = findingKeys(data.removed_findings)
  const changedKeys = endpointKeys(data.changed_endpoints)
  const onlyAKeys = endpointKeys(data.endpoints_only_in_a)
  const onlyBKeys = endpointKeys(data.endpoints_only_in_b)

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" onClick={() => navigate("/scans")}>
          ← Scan History
        </Button>
        <h1 className="text-xl font-semibold">Scan Comparison</h1>
      </div>

      {provisionalText && (
        <div
          data-compare-provisional=""
          className="flex items-start gap-3 rounded-md border px-4 py-3"
          style={{ background: "var(--ds-high-dim)", borderColor: "var(--ds-high-bdr)" }}
          role="status"
        >
          <AlertTriangle
            className="h-4 w-4 mt-0.5 shrink-0"
            style={{ color: "var(--ds-high)" }}
            aria-hidden="true"
          />
          <div className="flex flex-col gap-1">
            <span className="text-sm font-semibold">{provisionalText.title}</span>
            {/* 268: default foreground, not text-muted-foreground: muted text on the --ds-high-dim tint fails WCAG AA in dark (a11y:check:dark, compare color-contrast). */}
            <span className="text-sm">{provisionalText.body}</span>
          </div>
        </div>
      )}

      <Card>
        <CardContent className="grid grid-cols-2 gap-4 py-4 relative">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Scan A</p>
            <p className="text-sm">{formatDateTimeShort(data.scan_a.scanned_at)}</p>
            {statusA !== "complete" ? (
              <div className="mt-1"><StatusBadge status={statusA} /></div>
            ) : (
              <p className="text-2xl font-semibold font-data">{data.scan_a.score ?? "—"}</p>
            )}
            {/* Phase 258 D-03: each side's own calibration, from the API. */}
            <CalibrationNote
              profile={data.scan_a.calibration_profile}
              recorded={data.scan_a.calibration_recorded}
              note={data.scan_a.calibration_note}
            />
          </div>
          <div className="text-right">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Scan B</p>
            <p className="text-sm">{formatDateTimeShort(data.scan_b.scanned_at)}</p>
            {statusB !== "complete" ? (
              <div className="mt-1"><StatusBadge status={statusB} /></div>
            ) : (
              <p className="text-2xl font-semibold font-data">{data.scan_b.score ?? "—"}</p>
            )}
            <CalibrationNote
              profile={data.scan_b.calibration_profile}
              recorded={data.scan_b.calibration_recorded}
              note={data.scan_b.calibration_note}
            />
          </div>
          <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2">
            {/* 199 review WR-02: null delta = one or both sides unassessed — honest absence, not 0 */}
            {(prov || delta === null) && <Badge variant="outline">Score not comparable</Badge>}
            {!prov && delta !== null && delta > 0 && (
              <Badge className="bg-[hsl(var(--ds-ok,142_46%_46%))] text-white">
                <TrendingUp className="inline w-4 h-4 mr-1" />
                +{delta} pts improvement
              </Badge>
            )}
            {!prov && delta !== null && delta < 0 && (
              <Badge className="bg-[hsl(var(--destructive))] text-[hsl(var(--destructive-foreground))]">
                <TrendingDown className="inline w-4 h-4 mr-1" />
                {delta} pts regression
              </Badge>
            )}
            {!prov && delta === 0 && <Badge variant="outline">No score change</Badge>}
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="findings">
        <TabsList>
          <TabsTrigger value="findings">{prov ? "Findings" : `Findings (${totalFindings})`}</TabsTrigger>
          <TabsTrigger value="subscores">{prov ? "Subscores" : "Subscores (6)"}</TabsTrigger>
          <TabsTrigger value="endpoints">{prov ? "Endpoints" : `Endpoints (${totalEndpoints})`}</TabsTrigger>
        </TabsList>

        <TabsContent value="findings" className="space-y-6 mt-4">
          <div>
            <p className="text-sm font-semibold mb-2">Added <HeadingCount provisional={prov} n={data.added_findings.length} /></p>
            {data.added_findings.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {prov
                  ? compareProvisionalEmpty("added", suffix)
                  : "No new findings since the earlier scan."}
              </p>
            ) : (
              <Table regionLabel="Findings added since earlier scan">
                <TableHeader>
                  <TableRow>
                    <TableHead>Severity</TableHead>
                    <TableHead>Host</TableHead>
                    <TableHead>Port</TableHead>
                    <TableHead>Protocol</TableHead>
                    <TableHead>Finding</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.added_findings.map((f, i) => (
                    <FindingRow key={addedKeys[i]} finding={f} />
                  ))}
                </TableBody>
              </Table>
            )}
          </div>

          <div>
            <p className="text-sm font-semibold mb-2">Removed <HeadingCount provisional={prov} n={data.removed_findings.length} /></p>
            {data.removed_findings.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {prov
                  ? compareProvisionalEmpty("removed", suffix)
                  : "No findings resolved between these scans."}
              </p>
            ) : (
              <Table regionLabel="Findings resolved since earlier scan">
                <TableHeader>
                  <TableRow>
                    <TableHead>Severity</TableHead>
                    <TableHead>Host</TableHead>
                    <TableHead>Port</TableHead>
                    <TableHead>Protocol</TableHead>
                    <TableHead>Finding</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.removed_findings.map((f, i) => (
                    <FindingRow key={removedKeys[i]} finding={f} />
                  ))}
                </TableBody>
              </Table>
            )}
          </div>
        </TabsContent>

        <TabsContent value="subscores" className="mt-4">
          <Table regionLabel="Subscore comparison by pillar">
            <TableHeader>
              <TableRow>
                <TableHead>Pillar</TableHead>
                <TableHead>Scan A</TableHead>
                <TableHead>Scan B</TableHead>
                <TableHead>Δ</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(["hygiene", "modern_tls", "identity_trust", "agility_signals", "data_at_rest", "data_in_motion"] as const).map(key => {
                const d = data.subscore_deltas[key]
                const colorClass = d !== null && d > 0
                  ? "text-[hsl(var(--ds-ok))]"
                  : d !== null && d < 0
                    ? "text-destructive"
                    : "text-muted-foreground"
                return (
                  <TableRow key={key}>
                    <TableCell>{PILLAR_LABELS[key]}</TableCell>
                    <TableCell className="font-data">
                      {statusA !== "complete" ? <Withheld /> : data.scan_a.subscores[key] ?? "—"}
                    </TableCell>
                    <TableCell className="font-data">
                      {statusB !== "complete" ? <Withheld /> : data.scan_b.subscores[key] ?? "—"}
                    </TableCell>
                    <TableCell className={`font-data ${colorClass}`}>
                      {prov ? <Withheld /> : d === null ? "—" : d === 0 ? "±0" : d > 0 ? `+${d}` : `${d}`}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </TabsContent>

        <TabsContent value="endpoints" className="space-y-6 mt-4">
          <div>
            <p className="text-sm font-semibold mb-2">Changed <HeadingCount provisional={prov} n={data.changed_endpoints.length} /></p>
            {data.changed_endpoints.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {prov
                  ? compareProvisionalEmpty("changed", suffix)
                  : "No endpoint posture changes between these scans."}
              </p>
            ) : (
              <Table regionLabel="Endpoints with changed posture">
                <TableHeader>
                  <TableRow>
                    <TableHead>Host</TableHead>
                    <TableHead>Reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.changed_endpoints.map((ep, i) => (
                    <EndpointRow key={changedKeys[i]} ep={ep} />
                  ))}
                </TableBody>
              </Table>
            )}
          </div>

          <div>
            <p className="text-sm font-semibold mb-2">Only in A <HeadingCount provisional={prov} n={data.endpoints_only_in_a.length} /></p>
            {data.endpoints_only_in_a.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {prov
                  ? compareProvisionalEmpty("only_in_a", suffix)
                  : "No endpoints unique to this scan."}
              </p>
            ) : (
              <Table regionLabel="Endpoints only in scan A">
                <TableHeader>
                  <TableRow>
                    <TableHead>Host</TableHead>
                    <TableHead>Note</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.endpoints_only_in_a.map((ep, i) => (
                    <EndpointRow key={onlyAKeys[i]} ep={ep} />
                  ))}
                </TableBody>
              </Table>
            )}
          </div>

          <div>
            <p className="text-sm font-semibold mb-2">Only in B <HeadingCount provisional={prov} n={data.endpoints_only_in_b.length} /></p>
            {data.endpoints_only_in_b.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                {prov
                  ? compareProvisionalEmpty("only_in_b", suffix)
                  : "No endpoints unique to the earlier scan."}
              </p>
            ) : (
              <Table regionLabel="Endpoints only in scan B">
                <TableHeader>
                  <TableRow>
                    <TableHead>Host</TableHead>
                    <TableHead>Note</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.endpoints_only_in_b.map((ep, i) => (
                    <EndpointRow key={onlyBKeys[i]} ep={ep} />
                  ))}
                </TableBody>
              </Table>
            )}
          </div>
        </TabsContent>
      </Tabs>

      <div className="mt-8">
        <LifecycleEventList
          emptyFor="compare"
          heading={COMPARE_FLEET_DRIFT_HEADING}
          events={data.hardware_drift}
          historicalEvents={[]}
          hasPriorScan={true}
          lastScanDate={data.scan_b.scanned_at}
        />
      </div>
    </div>
  )
}
