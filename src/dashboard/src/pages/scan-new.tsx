import { useEffect, useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { fetchApi } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Checkbox } from "@/components/ui/checkbox"
import { Separator } from "@/components/ui/separator"
import type { AdvancedScanFields, AssessmentRequestFields, ConnectorOverlayValue, ScanSubmitRequest } from "@/types/api"
import { useVertical } from "@/context/vertical-context"
import { EffectiveConfigPanel } from "@/components/EffectiveConfigPanel"
import { InternalTargetWarning } from "@/components/InternalTargetWarning"
import { ConnectorsPanel } from "@/components/ConnectorsPanel"
import { AdvancedPanel } from "@/components/AdvancedPanel"
import { ReportDetailsPanel } from "@/components/ReportDetailsPanel"
import { EMPTY_OPENAPI, readFileBase64, validateSpecFile, type OpenApiState } from "@/lib/openapi-spec"
import { EMPTY_REPORT_DETAILS, type ReportDetailsErrors, type ReportDetailsValues } from "@/lib/report-details"

// D-07 semantics: comma/newline-separated free text -> string array.
function parseList(raw: string): string[] {
  return raw
    .split(/[,\n]/)
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0)
}

function buildAssessment(v: ReportDetailsValues): AssessmentRequestFields {
  const crown = parseList(v.crownJewels)
  return {
    ...(v.name.trim() ? { name: v.name.trim() } : {}),
    ...(v.reportOwner.trim() ? { report_owner: v.reportOwner.trim() } : {}),
    ...(v.timezone.trim() ? { timezone: v.timezone.trim() } : {}),
    ...(crown.length > 0 ? { crown_jewels: crown } : {}),
  }
}

const ASSESSMENT_ERROR_KEYS: Record<string, keyof ReportDetailsErrors> = {
  name: "name",
  report_owner: "reportOwner",
  timezone: "timezone",
  crown_jewels: "crownJewels",
  data_classification: "dataClassification",
}

const TEXTAREA_CLASS = [
  "flex w-full rounded-md border border-input bg-transparent px-3 py-2",
  "text-sm font-mono shadow-sm placeholder:text-muted-foreground",
  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
  "disabled:cursor-not-allowed disabled:opacity-50 resize-none",
].join(" ")

// Phase 250 Plan 13 (PARITY-12; D-09/D-11, UI-6/UI-7).
const PORT_SCOPE_STORAGE_KEY = "quirk.newScan.portScope"
const PORT_SCOPES: ReadonlyArray<ScanSubmitRequest["port_scope"]> = ["common", "top1000", "all", "custom"]

// T-250-51: localStorage is untrusted; unreadable, malformed or unknown-scope
// values are ignored silently (the server still validates ports on submit).
function readRememberedPortScope(): { scope: ScanSubmitRequest["port_scope"]; customPorts: string } | null {
  try {
    const raw = window.localStorage.getItem(PORT_SCOPE_STORAGE_KEY)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== "object" || parsed === null) return null
    const { scope, customPorts } = parsed as { scope?: unknown; customPorts?: unknown }
    if (typeof scope !== "string" || !PORT_SCOPES.includes(scope as ScanSubmitRequest["port_scope"])) return null
    return {
      scope: scope as ScanSubmitRequest["port_scope"],
      customPorts: typeof customPorts === "string" ? customPorts : "",
    }
  } catch {
    return null
  }
}

function rememberPortScope(scope: ScanSubmitRequest["port_scope"], customPorts: string): void {
  try {
    window.localStorage.setItem(PORT_SCOPE_STORAGE_KEY, JSON.stringify({ scope, customPorts }))
  } catch {
    // storage unavailable (private mode): not an error
  }
}

// GET /api/jobs/{id}/config -> form (keys equal ScanSubmitRequest fields, delta-only).
interface CloneForm {
  targets?: string
  profile?: ScanSubmitRequest["profile"]
  calibration?: ScanSubmitRequest["calibration"]
  enable_nmap?: boolean
  port_scope?: ScanSubmitRequest["port_scope"]
  custom_ports?: string
  connectors?: Record<string, ConnectorOverlayValue>
  advanced?: AdvancedScanFields
  include_ips?: string[]
  exclude_ips?: string[]
  assessment?: AssessmentRequestFields
  openapi_spec_url?: string
}
interface CloneConfigResponse {
  form: CloneForm
  notices?: { credentials_omitted?: boolean; uploaded_spec_omitted?: boolean }
}
type CloneState = "idle" | "loading" | "success" | "failed"

export function ScanNewPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const vertical = useVertical()
  const isReconstructed = searchParams.get("reconstructed") === "1"
  const [targets, setTargets] = useState(() => searchParams.get("target") ?? "")
  const [profile, setProfile] = useState<ScanSubmitRequest["profile"]>(
    () => (searchParams.get("profile") as ScanSubmitRequest["profile"]) ?? "standard",
  )
  const [calibration, setCalibration] = useState<ScanSubmitRequest["calibration"]>(
    () => (searchParams.get("calibration") as ScanSubmitRequest["calibration"]) ?? "balanced",
  )
  const cloneId = searchParams.get("clone")
  // UI-7 precedence: Clone pre-fill > remembered value > top1000.
  const [remembered] = useState(() => (cloneId ? null : readRememberedPortScope()))
  const [portScope, setPortScope] = useState<ScanSubmitRequest["port_scope"]>(() => remembered?.scope ?? "top1000")
  const [customPorts, setCustomPorts] = useState(() => remembered?.customPorts ?? "")
  const [portScopeRestored, setPortScopeRestored] = useState(() => remembered !== null && remembered.scope !== "top1000")
  const [cloneState, setCloneState] = useState<CloneState>(cloneId ? "loading" : "idle")
  const [cloneNotices, setCloneNotices] = useState<{ credentials_omitted: boolean; uploaded_spec_omitted: boolean }>(
    { credentials_omitted: false, uploaded_spec_omitted: false },
  )
  const [connectorsOpen, setConnectorsOpen] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const cloneLoading = cloneState === "loading"
  const [customPortsError, setCustomPortsError] = useState<string | null>(null)
  const [enableNmap, setEnableNmap] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Phase 193 Plan 07 (PARITY-02/PARITY-03): operator's connector toggle
  // delta (D-13, keys only for flags the operator touched) and request-scoped
  // credential values (D-12, never persisted, cleared after every submit).
  // Phase 197 Plan 02 (PARITY-05/PARITY-06): widened to
  // Record<string, ConnectorOverlayValue> to also carry the 37 connector
  // detail fields (targets/endpoints/timeouts) — the submit-body emptiness
  // guard below (`Object.keys(connectors).length > 0`) is UNCHANGED (D-08).
  const [connectors, setConnectors] = useState<Record<string, ConnectorOverlayValue>>({})
  const [credentials, setCredentials] = useState<Record<string, string>>({})
  // Phase 194 Plan 05 (PARITY-04, D-02): operator's Advanced-field delta
  // (keys only for fields the operator touched). Not cleared after submit
  // (unlike credentials) — these aren't secrets and a repeat scan should
  // retain them.
  const [advanced, setAdvanced] = useState<AdvancedScanFields>({})
  // D-08: a rejected-connector 422's `detail` renders here — a distinct
  // full-width destructive banner above Start Scan, never merged with the
  // plain inline `error` text used for field-validation failures.
  const [rejectionBanner, setRejectionBanner] = useState<string | null>(null)
  // Phase 250 / PARITY-10 (D-01, D-02, A-03): per-scan include/exclude lists
  // and Report details. `reportOpen` is lifted so Clone can auto-open it.
  const [includeIps, setIncludeIps] = useState("")
  const [excludeIps, setExcludeIps] = useState("")
  const [includeIpsError, setIncludeIpsError] = useState<string | null>(null)
  const [excludeIpsError, setExcludeIpsError] = useState<string | null>(null)
  const [reportDetails, setReportDetails] = useState<ReportDetailsValues>(EMPTY_REPORT_DETAILS)
  const [reportErrors, setReportErrors] = useState<ReportDetailsErrors>({})
  const [reportOpen, setReportOpen] = useState(false)
  // Phase 250 / PARITY-10 (D-04, A-07): OpenAPI spec upload or URL.
  const [openapi, setOpenapi] = useState<OpenApiState>(EMPTY_OPENAPI)
  const [openapiError, setOpenapiError] = useState<string | null>(null)

  const nmapForced = portScope === "top1000" || portScope === "all"

  // D-09/D-10: fetch the full job configuration once per clone id. A failure of
  // any kind falls back to the URL parameters (already applied by initialisers).
  useEffect(() => {
    if (!cloneId) return
    let cancelled = false
    ;(async () => {
      try {
        const resp = await fetchApi(`/api/jobs/${encodeURIComponent(cloneId)}/config`)
        if (!resp.ok) throw new Error(`status ${resp.status}`)
        const data = (await resp.json()) as CloneConfigResponse
        if (cancelled) return
        const f = data.form ?? {}
        if (typeof f.targets === "string") setTargets(f.targets)
        if (f.profile) setProfile(f.profile)
        if (f.calibration) setCalibration(f.calibration)
        setEnableNmap(f.enable_nmap === true)
        setPortScope(f.port_scope ?? "top1000")
        setCustomPorts(f.custom_ports ?? "")
        setPortScopeRestored(false)
        const cloneConnectors = f.connectors ?? {}
        const cloneAdvanced = f.advanced ?? {}
        const cloneAssessment = f.assessment ?? {}
        setConnectors(cloneConnectors)
        setAdvanced(cloneAdvanced)
        setIncludeIps((f.include_ips ?? []).join(", "))
        setExcludeIps((f.exclude_ips ?? []).join(", "))
        setReportDetails({
          name: cloneAssessment.name ?? "",
          reportOwner: cloneAssessment.report_owner ?? "",
          timezone: cloneAssessment.timezone ?? "",
          crownJewels: (cloneAssessment.crown_jewels ?? []).join(", "),
        })
        setOpenapi(f.openapi_spec_url ? { mode: "url", file: null, url: f.openapi_spec_url } : EMPTY_OPENAPI)
        // UI-6 [UI decision]: open the collapsibles that received a value.
        setConnectorsOpen(Object.keys(cloneConnectors).length > 0)
        setAdvancedOpen(Object.keys(cloneAdvanced).length > 0 || Boolean(f.openapi_spec_url))
        setReportOpen(Object.keys(cloneAssessment).length > 0 || Boolean(cloneAdvanced.data_classification))
        setCloneNotices({
          credentials_omitted: data.notices?.credentials_omitted === true,
          uploaded_spec_omitted: data.notices?.uploaded_spec_omitted === true,
        })
        setCloneState("success")
      } catch {
        if (!cancelled) setCloneState("failed")
      }
    })()
    return () => { cancelled = true }
  }, [cloneId])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setCustomPortsError(null)
    setRejectionBanner(null)
    setIncludeIpsError(null)
    setExcludeIpsError(null)
    setReportErrors({})
    setOpenapiError(null)
    const trimmed = targets.trim()
    if (!trimmed) {
      setError("Targets field is required.")
      return
    }
    // A-07: client blocks (UX only; the server cap is the authority).
    // UI-1: surface the rejection through the force-open path (never a silent no-op).
    const specFileError = openapi.mode === "upload" ? validateSpecFile(openapi.file) : null
    if (specFileError !== null) {
      setOpenapiError(specFileError)
      return
    }
    setSubmitting(true)
    try {
      // Phase 194 Plan 05 (PARITY-04, D-04/RESEARCH Pitfall 5): keep ONE
      // port-spec string in play. When the Custom port scope is active and
      // has a value, derive advanced.ports_tls from that same customPorts
      // string rather than introducing a second independent free-text
      // input — the backend merges the overlay LAST, so this is idempotent
      // for the custom-scope case and an intentional override for every
      // other scope.
      const advancedPayload: AdvancedScanFields = {
        ...advanced,
        ...(portScope === "custom" && customPorts.trim() ? { ports_tls: customPorts.trim() } : {}),
      }
      const includeList = parseList(includeIps)
      const excludeList = parseList(excludeIps)
      const assessmentPayload = buildAssessment(reportDetails)
      // A-07: the file is read only now, on Run Scan, never on selection.
      const specUpload = openapi.mode === "upload" && openapi.file
        ? { filename: openapi.file.name, content_b64: await readFileBase64(openapi.file) }
        : null
      const specUrl = openapi.mode === "url" ? openapi.url.trim() : ""
      const resp = await fetchApi("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          targets: trimmed,
          profile,
          calibration,
          enable_nmap: enableNmap || nmapForced,
          port_scope: portScope,
          ...(portScope === "custom" ? { custom_ports: customPorts } : {}),
          // D-13/D-11: only ride the request body when the operator actually
          // touched something — an untouched form submits exactly the body
          // it submitted before this phase.
          ...(Object.keys(connectors).length > 0 ? { connectors } : {}),
          ...(Object.keys(credentials).length > 0 ? { credentials } : {}),
          // D-02: same guard for the Advanced overlay — an untouched form
          // must submit the byte-identical body it submitted before this
          // phase (the same rule Phase 193 applied to `connectors`).
          ...(Object.keys(advancedPayload).length > 0 ? { advanced: advancedPayload } : {}),
          // Phase 250 (D-01, D-02): delta-only, same untouched-form rule.
          ...(includeList.length > 0 ? { include_ips: includeList } : {}),
          ...(excludeList.length > 0 ? { exclude_ips: excludeList } : {}),
          ...(Object.keys(assessmentPayload).length > 0 ? { assessment: assessmentPayload } : {}),
          ...(specUpload ? { openapi_spec_upload: specUpload } : {}),
          ...(specUrl ? { openapi_spec_url: specUrl } : {}),
        } satisfies ScanSubmitRequest),
      })
      if (resp.status === 422) {
        const body = await resp.json().catch(() => ({}))
        const detail = body?.detail
        if (Array.isArray(detail) && detail.length > 0) {
          const msg = detail[0]?.msg ?? "Validation failed."
          if (trimmed.startsWith("@")) {
            setError("@file paths are not supported from the dashboard. Use the CLI to run file-based scans.")
          } else if (detail[0]?.loc?.includes("custom_ports") || msg.toLowerCase().includes("custom_ports")) {
            setCustomPortsError(msg)
          } else if (detail[0]?.loc?.includes("include_ips")) {
            setIncludeIpsError(msg)
          } else if (detail[0]?.loc?.includes("exclude_ips")) {
            setExcludeIpsError(msg)
          } else if (detail[0]?.loc?.includes("openapi_spec_url") || detail[0]?.loc?.includes("openapi_spec_upload")) {
            setOpenapiError(msg)
          } else if (detail[0]?.loc?.includes("assessment")) {
            const leaf = String(detail[0].loc.find((l: unknown) => typeof l === "string" && l in ASSESSMENT_ERROR_KEYS) ?? "")
            const key = ASSESSMENT_ERROR_KEYS[leaf]
            if (key) {
              setReportErrors({ [key]: msg })
              setReportOpen(true)
            } else {
              setError(msg)
            }
          } else if (detail[0]?.loc?.includes("advanced")) {
            // D-03: server 422 is the authority for Advanced fields — render
            // the field name + server-provided reason in the existing
            // destructive banner, per the UI-SPEC copy contract.
            const fieldName = String(detail[0].loc[detail[0].loc.length - 1])
            if (fieldName === "data_classification") {
              setReportErrors({ dataClassification: msg })
              setReportOpen(true)
              return
            }
            setRejectionBanner(`Invalid ${fieldName}: ${msg}. Fix the value above and resubmit.`)
          } else {
            setError(msg)
          }
        } else if (typeof detail === "string") {
          // D-08: a rejected-connector 422 carries a plain string `detail`
          // naming every offending connector + reason — rendered as a
          // distinct destructive banner, visually separate from the panel's
          // amber D-15 warnings.
          setRejectionBanner(`Scan rejected: ${detail}`)
        } else {
          setError("Validation failed.")
        }
        return
      }
      if (!resp.ok) {
        setError(`Scan could not be started: API returned ${resp.status}. Check the targets format and try again.`)
        return
      }
      const data: { job_id: string; status: string; credential_warnings?: { connector: string; message: string }[] } =
        await resp.json()
      // D-12: credentials are request-scoped only — clear them after a
      // successful submit so a repeat visit (or "Run again") re-opens empty.
      setCredentials({})
      // D-11: remember the port scope only after a 2xx submit.
      rememberPortScope(portScope, customPorts)
      // Phase 193 review WR-01: navigation unmounts this page, so warnings
      // rendered here were never visible. D-15 warnings ride the navigation
      // state and are rendered on the job page instead.
      navigate(`/scan/job/${data.job_id}`, {
        state:
          data.credential_warnings && data.credential_warnings.length > 0
            ? { credentialWarnings: data.credential_warnings }
            : undefined,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : "Network error.")
    } finally {
      setSubmitting(false)
    }
  }

  function applyPreset() {
    if (!vertical.preset) return
    setTargets(vertical.preset.targets)
    setProfile(vertical.preset.profile as ScanSubmitRequest["profile"])
    setCalibration(vertical.preset.calibration as ScanSubmitRequest["calibration"])
  }

  return (
    <Card className="max-w-[640px] mx-auto mt-16 px-6 py-6">
      <h1 className="text-xl font-semibold">New Scan</h1>
      <p className="text-sm text-muted-foreground mt-1">Configure and run a scan from the dashboard.</p>

      {/* Vertical preset banner — only rendered when active vertical has a preset */}
      {vertical.preset != null && (
        <div
          className="flex items-center justify-between gap-3 rounded-md border px-3 py-2.5 mt-3"
          style={{ background: "var(--ds-accent-dim)", borderColor: "var(--ds-accent-bdr)" }}
        >
          <div className="flex items-center gap-2">
            <vertical.Icon
              className="h-4 w-4 flex-shrink-0"
              style={{ color: vertical.accentColor }}
              aria-hidden="true"
            />
            <span className="text-xs text-muted-foreground">
              <span className="font-semibold" style={{ color: vertical.accentColor }}>
                {vertical.label} preset
              </span>
              {" — "}{vertical.preset.description}
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="flex-shrink-0 text-xs h-7 px-2 border-accent/40 hover:bg-accent/10"
            style={{ color: vertical.accentColor }}
            onClick={applyPreset}
          >
            Apply
          </Button>
        </div>
      )}

      <Separator className="my-4" />

      <form onSubmit={handleSubmit}>
       {/* UI-6: a disabled fieldset disables every native control while the clone loads. */}
       <fieldset disabled={cloneLoading} className="space-y-6 min-w-0 border-0 p-0 m-0">
        {cloneState === "success" && (
          <div role="status" className="rounded-md border border-border bg-secondary px-4 py-3 text-sm">
            <p className="text-base font-semibold">Cloned from a previous scan</p>
            <p className="text-sm text-muted-foreground mt-1">
              Ports, connectors and Advanced settings are copied. Credentials are not copied. Re-enter them under Connectors before you run the scan.
            </p>
            {cloneNotices.uploaded_spec_omitted && (
              <p className="text-sm text-muted-foreground mt-1">
                The uploaded OpenAPI spec is not copied. Upload it again under Advanced if you need it.
              </p>
            )}
          </div>
        )}
        {cloneState === "failed" && (
          <div
            role="status"
            className="rounded-md border px-4 py-3 text-sm"
            style={{
              backgroundColor: "hsl(var(--ds-high-dim, 30 80% 50% / 0.10))",
              borderColor: "hsl(var(--ds-high-bdr, 30 80% 50% / 0.30))",
              color: "hsl(var(--ds-high, 30 80% 50%))",
            }}
          >
            <p className="font-semibold">Scan configuration not available</p>
            <p className="text-xs mt-1">Only targets, profile and calibration were copied. Review the form before you run the scan.</p>
          </div>
        )}
        {/* Targets field */}
        <div className="space-y-2">
          {isReconstructed && (
            <div
              role="status"
              className="rounded-md border px-4 py-3 text-sm mb-2"
              style={{
                backgroundColor: "hsl(var(--ds-high-dim, 30 80% 50% / 0.10))",
                borderColor: "hsl(var(--ds-high-bdr, 30 80% 50% / 0.30))",
                color: "hsl(var(--ds-high, 30 80% 50%))",
              }}
            >
              <p className="font-semibold">Targets reconstructed from scan results</p>
              <p className="text-xs mt-1">This clone was launched from the CLI. Review the target list before submitting.</p>
            </div>
          )}
          <Label htmlFor="targets">Targets</Label>
          <textarea
            id="targets"
            rows={4}
            value={targets}
            onChange={(e) => setTargets(e.target.value)}
            placeholder="192.168.1.0/24, api.example.com"
            className={[
              "flex w-full rounded-md border border-input bg-transparent px-3 py-2",
              "text-sm font-mono shadow-sm placeholder:text-muted-foreground",
              "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
              "disabled:cursor-not-allowed disabled:opacity-50 resize-none",
            ].join(" ")}
            disabled={submitting}
            aria-describedby="targets-help"
          />
          <p id="targets-help" className="text-xs text-muted-foreground">
            Enter a hostname, IP address, CIDR range, or comma-separated list. Example: 192.168.1.0/24, api.example.com
          </p>

          <div className="space-y-2">
            <Label htmlFor="include_ips">Additional IPs</Label>
            <textarea
              id="include_ips"
              rows={2}
              value={includeIps}
              onChange={(e) => setIncludeIps(e.target.value)}
              placeholder="10.0.5.20, 10.0.5.21"
              className={TEXTAREA_CLASS}
              disabled={submitting}
              aria-describedby="include_ips-help"
            />
            <p id="include_ips-help" className="text-xs text-muted-foreground">
              IP addresses to scan in addition to the targets above. Comma or newline-separated.
            </p>
            {includeIpsError && <p className="text-sm text-destructive mt-1">{includeIpsError}</p>}
          </div>
          <div className="space-y-2">
            <Label htmlFor="exclude_ips">Exclude</Label>
            <textarea
              id="exclude_ips"
              rows={2}
              value={excludeIps}
              onChange={(e) => setExcludeIps(e.target.value)}
              placeholder="10.0.5.0/30, printer.corp.example"
              className={TEXTAREA_CLASS}
              disabled={submitting}
              aria-describedby="exclude_ips-help"
            />
            <p id="exclude_ips-help" className="text-xs text-muted-foreground">
              IPs, CIDR ranges or hostnames to skip. Comma or newline-separated.
            </p>
            {excludeIpsError && <p className="text-sm text-destructive mt-1">{excludeIpsError}</p>}
          </div>
        </div>

        {/* Profile selector */}
        <div className="space-y-2">
          <Label>Scan Profile</Label>
          <RadioGroup
            value={profile}
            onValueChange={(v) => setProfile(v as ScanSubmitRequest["profile"])}
            className="space-y-2"
          >
            <div className="flex items-start gap-3">
              <RadioGroupItem value="quick" id="profile-quick" className="mt-0.5" />
              <div>
                <Label htmlFor="profile-quick" className="font-medium cursor-pointer">Quick</Label>
                <p className="text-xs text-muted-foreground">Fast surface scan, reduced scanner depth</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="standard" id="profile-standard" className="mt-0.5" />
              <div>
                <Label htmlFor="profile-standard" className="font-medium cursor-pointer">Standard</Label>
                <p className="text-xs text-muted-foreground">Full scan, balanced depth (recommended)</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="deep" id="profile-deep" className="mt-0.5" />
              <div>
                <Label htmlFor="profile-deep" className="font-medium cursor-pointer">Deep</Label>
                <p className="text-xs text-muted-foreground">Maximum scanner depth, slower runtime</p>
              </div>
            </div>
          </RadioGroup>
        </div>

        {/* Calibration selector */}
        <div className="space-y-2">
          <Label>Calibration</Label>
          <RadioGroup
            value={calibration}
            onValueChange={(v) => setCalibration(v as ScanSubmitRequest["calibration"])}
            className="space-y-2"
          >
            <div className="flex items-start gap-3">
              <RadioGroupItem value="strict" id="calibration-strict" className="mt-0.5" />
              <div>
                <Label htmlFor="calibration-strict" className="font-medium cursor-pointer">Strict</Label>
                <p className="text-xs text-muted-foreground">Fail on partial evidence</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="balanced" id="calibration-balanced" className="mt-0.5" />
              <div>
                <Label htmlFor="calibration-balanced" className="font-medium cursor-pointer">Balanced</Label>
                <p className="text-xs text-muted-foreground">Recommended for most environments</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="lenient" id="calibration-lenient" className="mt-0.5" />
              <div>
                <Label htmlFor="calibration-lenient" className="font-medium cursor-pointer">Lenient</Label>
                <p className="text-xs text-muted-foreground">Pass with limited evidence</p>
              </div>
            </div>
          </RadioGroup>
        </div>

        {/* Port Scope selector */}
        <div className="space-y-2">
          <Label>Port Scope</Label>
          {portScopeRestored && (
            <p className="text-xs text-muted-foreground">Restored from your last scan.</p>
          )}
          <RadioGroup
            value={portScope}
            onValueChange={(v) => { setPortScope(v as ScanSubmitRequest["port_scope"]); setPortScopeRestored(false) }}
            className="space-y-2"
          >
            <div className="flex items-start gap-3">
              <RadioGroupItem value="top1000" id="scope-top1000" className="mt-0.5" />
              <div>
                <Label htmlFor="scope-top1000" className="font-medium cursor-pointer">Top 1000 ports</Label>
                <p className="text-xs text-muted-foreground">nmap --top-ports 1000; recommended default</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="common" id="scope-common" className="mt-0.5" />
              <div>
                <Label htmlFor="scope-common" className="font-medium cursor-pointer">Common TLS ports</Label>
                <p className="text-xs text-muted-foreground">17 curated TLS ports; fast, no nmap required</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="all" id="scope-all" className="mt-0.5" />
              <div>
                <Label htmlFor="scope-all" className="font-medium cursor-pointer">All ports</Label>
                <p className="text-xs text-muted-foreground">All 65535 TCP ports (-p-); exhaustive, slow</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <RadioGroupItem value="custom" id="scope-custom" className="mt-0.5" />
              <div>
                <Label htmlFor="scope-custom" className="font-medium cursor-pointer">Custom</Label>
                <p className="text-xs text-muted-foreground">Specify ports, e.g. 443,8000-9000,15449</p>
              </div>
            </div>
          </RadioGroup>
          {portScope === "custom" && (
            <div className="mt-2">
              <Input
                id="custom_ports"
                placeholder="443,8000-9000,15449"
                value={customPorts}
                onChange={(e) => setCustomPorts(e.target.value)}
                disabled={submitting}
              />
              {customPortsError && (
                <p className="text-sm text-destructive mt-1">{customPortsError}</p>
              )}
            </div>
          )}
        </div>

        {/* Options: nmap */}
        <div className="space-y-2">
          <Label>Options</Label>
          <div className="flex items-start gap-3">
            <Checkbox
              id="enable_nmap"
              checked={enableNmap || nmapForced}
              onCheckedChange={(checked: boolean | "indeterminate") => {
                if (!nmapForced) setEnableNmap(checked === true)
              }}
              disabled={submitting || nmapForced}
              className="mt-0.5"
            />
            <div>
              <Label htmlFor="enable_nmap" className="font-medium cursor-pointer">Enable nmap discovery</Label>
              <p className="text-xs text-muted-foreground">
                {nmapForced
                  ? "Required for Top 1000 / All ports coverage"
                  : "Requires nmap installed on the server. Adds network-layer host discovery."}
              </p>
            </div>
          </div>
        </div>

        <Separator />

        <ConnectorsPanel
          connectors={connectors}
          onConnectorsChange={setConnectors}
          credentials={credentials}
          onCredentialsChange={setCredentials}
          presetState={null}
          defaultOpen={connectorsOpen}
        />

        <AdvancedPanel
          advanced={advanced}
          onAdvancedChange={setAdvanced}
          presetState={null}
          disabled={submitting}
          defaultOpen={advancedOpen}
          openapi={openapi}
          onOpenApiChange={(next) => { setOpenapi(next); setOpenapiError(null) }}
          openapiError={openapiError}
        />
        {portScope === "custom" && (
          <p className="text-xs text-muted-foreground -mt-4">
            Also applied via the Custom port scope above.
          </p>
        )}

        <ReportDetailsPanel
          values={reportDetails}
          onValuesChange={setReportDetails}
          advanced={advanced}
          onAdvancedChange={setAdvanced}
          errors={reportErrors}
          open={reportOpen}
          onOpenChange={setReportOpen}
          disabled={submitting}
        />

        <EffectiveConfigPanel
          includeIps={parseList(includeIps)}
          excludeIps={parseList(excludeIps)}
          assessment={buildAssessment(reportDetails)}
          openapiSpecUrl={openapi.mode === "url" ? openapi.url.trim() : undefined}
          openapiSpecUploadName={openapi.mode === "upload" ? openapi.file?.name : undefined}
          targets={targets}
          profile={profile}
          calibration={calibration}
          enableNmap={enableNmap || nmapForced}
          portScope={portScope}
          customPorts={customPorts}
          connectors={connectors}
          advanced={advanced}
          credentialKeys={Object.keys(credentials).filter((k) => credentials[k])}
        />

        <InternalTargetWarning connectors={connectors} />

        {rejectionBanner && (
          <div
            className="rounded-md border px-4 py-3 text-sm text-destructive w-full"
            style={{ borderColor: "hsl(var(--destructive))" }}
            role="alert"
          >
            {rejectionBanner}
          </div>
        )}

        <Button
          type="submit"
          variant="default"
          className="w-full h-11"
          disabled={submitting}
        >
          {cloneLoading ? "Loading scan configuration..." : submitting ? "Starting scan..." : "Run Scan"}
        </Button>

        {error && (
          <p className="text-sm text-destructive mt-2">{error}</p>
        )}
       </fieldset>
      </form>
    </Card>
  )
}
