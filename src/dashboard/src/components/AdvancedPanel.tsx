import { ChevronDown, Upload } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import {
  Collapsible, CollapsibleContent, CollapsibleTrigger,
} from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { useEffect, useRef, useState } from "react"
import type { AdvancedScanFields } from "@/types/api"
import {
  EMPTY_OPENAPI, formatFileSize, validateSpecFile,
  type OpenApiMode, type OpenApiState,
} from "@/lib/openapi-spec"

/**
 * Phase 194 Plan 05 (PARITY-04 — D-01..D-04, D-19, D-21): "Advanced" scan
 * fields panel on the scan-submit form. Structural analog of
 * ConnectorsPanel.tsx's collapsible shell and delta-only toggle pattern,
 * minus the availability fetch — there is no server-side "advanced field
 * availability" probe, every field here is always settable.
 *
 * D-02: every change handler writes ONLY the touched key into the delta
 * map via `setField()`, which also DELETES a key when the operator clears
 * a field back to empty rather than sending "" / NaN. A field the operator
 * never touched never appears in the map, so an untouched form submits the
 * byte-identical body it submitted before this phase.
 *
 * D-19: the TLS Enumeration Mode select offers exactly Fast/Deep — no
 * "Off" option, since the scanner silently coerces anything else to
 * "fast". D-21: Data Classification offers exactly
 * Public/Internal/Confidential/Regulated — never the legacy value that
 * exists nowhere in the codebase.
 *
 * D-18 / backlog 999.106: `ports_ssh` has no backend counterpart and is
 * explicitly out of scope — no field for it is rendered here. Do not add
 * one without first landing the backend field.
 */

interface AdvancedPanelProps {
  advanced: AdvancedScanFields
  onAdvancedChange: (next: AdvancedScanFields) => void
  presetState: AdvancedScanFields | null
  disabled?: boolean
  // Phase 250 / PARITY-10 (D-04, A-07): OpenAPI Spec subsection state.
  openapi?: OpenApiState
  onOpenApiChange?: (next: OpenApiState) => void
  openapiError?: string | null
  // D-09: lets Clone auto-open the panel when a cloned value lands inside it.
  defaultOpen?: boolean
}

const PORT_SPEC_HINT_RE = /^[0-9,\-\s]*$/

// Phase 198 Plan 02 (PARITY-08/PARITY-09, D-07): the 11 per-scanner
// timeouts, in TimeoutsCfg declaration order — short visual label + full
// aria-label phrase (the compact grid's visual label omits "(seconds)").
const TIMEOUT_SCANNER_FIELDS: {
  key: keyof AdvancedScanFields
  short: string
  aria: string
}[] = [
  { key: "timeout_fingerprint_seconds", short: "Fingerprint", aria: "Fingerprint scanner timeout, seconds" },
  { key: "timeout_jwt_seconds", short: "JWT", aria: "JWT scanner timeout, seconds" },
  { key: "timeout_container_seconds", short: "Container", aria: "Container scanner timeout, seconds" },
  { key: "timeout_source_seconds", short: "Source", aria: "Source scanner timeout, seconds" },
  { key: "timeout_dnssec_seconds", short: "DNSSEC", aria: "DNSSEC scanner timeout, seconds" },
  { key: "timeout_saml_seconds", short: "SAML", aria: "SAML scanner timeout, seconds" },
  { key: "timeout_kerberos_seconds", short: "Kerberos", aria: "Kerberos scanner timeout, seconds" },
  { key: "timeout_vault_seconds", short: "Vault", aria: "Vault scanner timeout, seconds" },
  { key: "timeout_db_connect_seconds", short: "DB Connect", aria: "DB Connect scanner timeout, seconds" },
  { key: "timeout_broker_seconds", short: "Broker", aria: "Broker scanner timeout, seconds" },
  { key: "timeout_email_seconds", short: "Email", aria: "Email scanner timeout, seconds" },
]

// Phase 198 Plan 02 (PARITY-08/PARITY-09, D-02): 5 live-enumerated
// concurrency knobs, in ScanCfg declaration order.
const CONCURRENCY_FIELDS: {
  key: keyof AdvancedScanFields
  label: string
  helper?: string
}[] = [
  { key: "scan_concurrency", label: "Scan concurrency" },
  { key: "fingerprint_concurrency", label: "Fingerprint concurrency" },
  { key: "tls_concurrency", label: "TLS concurrency" },
  { key: "ssh_concurrency", label: "SSH concurrency" },
  {
    key: "motion_concurrency",
    label: "Motion concurrency",
    helper: "Shared worker pool for email and broker connector scanning.",
  },
]

function isEmptyValue(value: unknown): boolean {
  if (value === "" || value === null || value === undefined) return true
  if (typeof value === "number" && Number.isNaN(value)) return true
  return false
}

export function AdvancedPanel(props: AdvancedPanelProps) {
  const { advanced, onAdvancedChange, presetState, disabled } = props
  const openapi = props.openapi ?? EMPTY_OPENAPI
  const openapiError = props.openapiError ?? null
  const [open, setOpen] = useState(props.defaultOpen ?? false)
  // Adjust state during render (no effect) when defaultOpen flips to true later.
  const [prevDefaultOpen, setPrevDefaultOpen] = useState(props.defaultOpen ?? false)
  if ((props.defaultOpen ?? false) !== prevDefaultOpen) {
    setPrevDefaultOpen(props.defaultOpen ?? false)
    if (props.defaultOpen) setOpen(true)
  }
  const fileInputRef = useRef<HTMLInputElement>(null)
  // UI-1: a rejected spec (client or server) force-opens the panel; move focus
  // to the OpenAPI control so the operator lands on what to fix.
  useEffect(() => {
    if (openapiError === null) return
    const target = document.getElementById(
      openapi.mode === "url" ? "openapi-spec-url"
        : openapi.file ? "openapi-spec-remove" : "openapi-spec-choose",
    )
    target?.focus()
  }, [openapiError, openapi.mode, openapi.file])
  const specSet = (openapi.mode === "upload" && openapi.file !== null)
    || (openapi.mode === "url" && openapi.url.trim() !== "")
  const fileError = openapi.mode === "upload" ? validateSpecFile(openapi.file) : null

  function changeMode(mode: OpenApiMode) {
    // Switching back to No spec (or between modes) clears file and URL.
    props.onOpenApiChange?.({ mode, file: null, url: "" })
  }

  function setField<K extends keyof AdvancedScanFields>(key: K, value: AdvancedScanFields[K]) {
    if (isEmptyValue(value)) {
      // D-02: clearing a field back to empty DELETES the key from the
      // delta map rather than sending "" / NaN.
      const next = { ...advanced }
      delete next[key]
      onAdvancedChange(next)
      return
    }
    onAdvancedChange({ ...advanced, [key]: value })
  }

  function isSet(key: keyof AdvancedScanFields): boolean {
    return key in advanced
  }

  // Not a component (lowercase, invoked as a plain function via {}) —
  // avoids the react-hooks/static-components lint rule that flags a
  // component defined inside another component's render body.
  function renderSetBadge(field: keyof AdvancedScanFields) {
    if (!isSet(field)) return null
    return (
      <Badge variant="outline" className="text-[var(--ds-accent)] border-[var(--ds-accent)] ml-2">
        Set
      </Badge>
    )
  }

  const portsTlsValue = advanced.ports_tls ?? ""
  const portsTlsInvalid = portsTlsValue.length > 0 && !PORT_SPEC_HINT_RE.test(portsTlsValue)

  // Phase 198 / D-03: tls_designated_ports clones ports_tls's format check.
  const tlsDesignatedPortsValue = advanced.tls_designated_ports ?? ""
  const tlsDesignatedPortsInvalid =
    tlsDesignatedPortsValue.length > 0 && !PORT_SPEC_HINT_RE.test(tlsDesignatedPortsValue)

  return (
    <Collapsible open={open || openapiError !== null} onOpenChange={setOpen} className="mb-6">
      <CollapsibleTrigger className="flex items-center gap-1 text-sm text-muted-foreground hover:text-[var(--ds-accent)] data-[state=open]:text-[var(--ds-accent)]">
        Advanced
        <ChevronDown
          className="h-3.5 w-3.5 transition-transform duration-200 data-[state=open]:rotate-180"
          aria-hidden="true"
        />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <Card className="mt-2 p-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* TLS Ports */}
            <div>
              <Label htmlFor="advanced-ports-tls" className="text-xs flex items-center">
                TLS Ports
                {renderSetBadge("ports_tls")}
              </Label>
              <p className="text-xs text-muted-foreground mt-1">
                Comma-separated ports or ranges, e.g. 443,8443,9000-9010
              </p>
              <Input
                id="advanced-ports-tls"
                value={portsTlsValue}
                onChange={(e) => setField("ports_tls", e.target.value)}
                disabled={disabled}
                placeholder={presetState?.ports_tls}
                className="mt-1"
              />
              {portsTlsInvalid && (
                <p className="text-xs mt-1" style={{ color: "var(--ds-high)" }}>
                  Ports must be numbers, ranges, or commas.
                </p>
              )}
            </div>

            {/* TLS-Designated Ports — Phase 198 D-03: clones ports_tls wholesale */}
            <div>
              <Label htmlFor="advanced-tls-designated-ports" className="text-xs flex items-center">
                TLS-Designated Ports
                {renderSetBadge("tls_designated_ports")}
              </Label>
              <p className="text-xs text-muted-foreground mt-1">
                Ports where you expect TLS. If plaintext HTTP answers on one of these ports, the
                finding is reported as &apos;HTTP on TLS-designated port&apos; (HIGH), or as
                &apos;mTLS required&apos; / &apos;TLS handshake blocked assessment&apos; when the
                TLS probe on that port says so. Nothing is scanned differently. Comma-separated
                ports or ranges, e.g. 8443,9443.
              </p>
              <Input
                id="advanced-tls-designated-ports"
                aria-label="TLS-Designated Ports"
                value={tlsDesignatedPortsValue}
                onChange={(e) => setField("tls_designated_ports", e.target.value)}
                disabled={disabled}
                placeholder={presetState?.tls_designated_ports}
                className="mt-1"
              />
              {tlsDesignatedPortsInvalid && (
                <p className="text-xs mt-1" style={{ color: "var(--ds-high)" }}>
                  Ports must be numbers, ranges, or commas.
                </p>
              )}
            </div>

            {/* TLS Enumeration Mode — D-19: Fast/Deep only, disabled mode excluded */}
            <div>
              <Label className="text-xs flex items-center">
                TLS Enumeration Mode
                {renderSetBadge("tls_enum_mode")}
              </Label>
              <p className="text-xs text-muted-foreground mt-1">
                The scanner has no off mode — anything other than Fast or Deep is silently
                coerced to Fast.
              </p>
              <Select
                value={advanced.tls_enum_mode ?? ""}
                onValueChange={(v) => setField("tls_enum_mode", v as AdvancedScanFields["tls_enum_mode"])}
                disabled={disabled}
              >
                <SelectTrigger className="mt-1" aria-label="TLS Enumeration Mode">
                  <SelectValue placeholder={presetState?.tls_enum_mode ?? "Select mode"} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="fast">Fast</SelectItem>
                  <SelectItem value="deep">Deep</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Discovery Options — include_sni only; enable_nmap has its own top-level checkbox */}
            <div>
              <Label className="text-xs flex items-center">
                Discovery Options
                {renderSetBadge("include_sni")}
              </Label>
              <div className="flex items-center gap-2 mt-2">
                <Switch
                  checked={advanced.include_sni ?? presetState?.include_sni ?? false}
                  onCheckedChange={(checked) => setField("include_sni", checked === true)}
                  disabled={disabled}
                  aria-label="Send SNI during TLS probes"
                />
                <span className="text-sm">Send SNI during TLS probes</span>
              </div>
            </div>

            {/* Timeouts (retry controls retired, Phase 249 D-03) */}
            <div>
              <Label className="text-xs flex items-center">
                Timeouts
              </Label>
              <div className="space-y-2 mt-1">
                <div>
                  <Label htmlFor="advanced-timeout-default" className="text-xs text-muted-foreground flex items-center">
                    Default timeout (seconds)
                    {renderSetBadge("timeout_default_seconds")}
                  </Label>
                  <Input
                    id="advanced-timeout-default"
                    type="number"
                    min={1}
                    max={300}
                    value={advanced.timeout_default_seconds ?? ""}
                    onChange={(e) => setField(
                      "timeout_default_seconds",
                      e.target.value === "" ? undefined : Number(e.target.value),
                    )}
                    disabled={disabled}
                    placeholder={presetState?.timeout_default_seconds?.toString()}
                  />
                </div>
                <div>
                  <Label htmlFor="advanced-timeout-tls" className="text-xs text-muted-foreground flex items-center">
                    TLS timeout (seconds)
                    {renderSetBadge("timeout_tls_seconds")}
                  </Label>
                  <Input
                    id="advanced-timeout-tls"
                    type="number"
                    min={1}
                    max={300}
                    value={advanced.timeout_tls_seconds ?? ""}
                    onChange={(e) => setField(
                      "timeout_tls_seconds",
                      e.target.value === "" ? undefined : Number(e.target.value),
                    )}
                    disabled={disabled}
                    placeholder={presetState?.timeout_tls_seconds?.toString()}
                  />
                </div>
                <div>
                  <Label htmlFor="advanced-timeout-ssh" className="text-xs text-muted-foreground flex items-center">
                    SSH timeout (seconds)
                    {renderSetBadge("timeout_ssh_seconds")}
                  </Label>
                  <Input
                    id="advanced-timeout-ssh"
                    type="number"
                    min={1}
                    max={300}
                    value={advanced.timeout_ssh_seconds ?? ""}
                    onChange={(e) => setField(
                      "timeout_ssh_seconds",
                      e.target.value === "" ? undefined : Number(e.target.value),
                    )}
                    disabled={disabled}
                    placeholder={presetState?.timeout_ssh_seconds?.toString()}
                  />
                </div>
              </div>
            </div>

            {/* Per-Scanner Timeouts — Phase 198 D-07: compact nested grid */}
            <div>
              <Label className="text-xs flex items-center">
                Per-Scanner Timeouts
              </Label>
              <p className="text-xs text-muted-foreground mt-1">
                Overrides the default timeout above for specific scanner types (seconds).
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-2 mt-1">
                {TIMEOUT_SCANNER_FIELDS.map((field) => (
                  <div key={field.key}>
                    <Label htmlFor={`advanced-${field.key}`} className="text-xs text-muted-foreground flex items-center">
                      {field.short}
                      {renderSetBadge(field.key)}
                    </Label>
                    <Input
                      id={`advanced-${field.key}`}
                      aria-label={field.aria}
                      type="number"
                      min={1}
                      max={600}
                      value={(advanced[field.key] as number | undefined) ?? ""}
                      onChange={(e) => setField(
                        field.key,
                        e.target.value === "" ? undefined : Number(e.target.value),
                      )}
                      disabled={disabled}
                      placeholder={(presetState?.[field.key] as number | undefined)?.toString()}
                    />
                  </div>
                ))}
              </div>
            </div>

            {/* Concurrency — Phase 198 D-02: stacked fields, not the compact grid */}
            <div>
              <Label className="text-xs flex items-center">
                Concurrency
              </Label>
              <p className="text-xs text-muted-foreground mt-1">
                Worker pool sizes for parallel scanning (higher = faster, more load).
              </p>
              <div className="space-y-2 mt-1">
                {CONCURRENCY_FIELDS.map((field) => (
                  <div key={field.key}>
                    <Label htmlFor={`advanced-${field.key}`} className="text-xs text-muted-foreground flex items-center">
                      {field.label}
                      {renderSetBadge(field.key)}
                    </Label>
                    {field.helper && (
                      <p className="text-xs text-muted-foreground">{field.helper}</p>
                    )}
                    <Input
                      id={`advanced-${field.key}`}
                      type="number"
                      min={1}
                      max={500}
                      value={(advanced[field.key] as number | undefined) ?? ""}
                      onChange={(e) => setField(
                        field.key,
                        e.target.value === "" ? undefined : Number(e.target.value),
                      )}
                      disabled={disabled}
                      placeholder={(presetState?.[field.key] as number | undefined)?.toString()}
                    />
                  </div>
                ))}
              </div>
            </div>
          </div>
          {props.onOpenApiChange && (
            <>
              <Separator className="my-4" />
              <div>
                <Label id="openapi-spec-heading" className="text-xs flex items-center">
                  OpenAPI Spec
                  {specSet && (
                    <Badge variant="outline" className="text-[var(--ds-accent)] border-[var(--ds-accent)] ml-2">
                      Set
                    </Badge>
                  )}
                </Label>
                <RadioGroup
                  aria-labelledby="openapi-spec-heading"
                  value={openapi.mode}
                  onValueChange={(v) => changeMode(v as OpenApiMode)}
                  disabled={disabled}
                  className="mt-2 space-y-2"
                >
                  {([
                    ["none", "No spec", "The API scan runs without an OpenAPI spec."],
                    ["upload", "Upload a file", "JSON or YAML, up to 5 MB. Stored with this scan's output."],
                    ["url", "Use a URL", "http or https only. The URL must pass the server's target policy."],
                  ] as const).map(([value, label, desc]) => (
                    <div key={value} className="flex items-start gap-3">
                      <RadioGroupItem value={value} id={`openapi-mode-${value}`} className="mt-0.5" />
                      <div>
                        <Label htmlFor={`openapi-mode-${value}`} className="text-sm">{label}</Label>
                        <p className="text-xs text-muted-foreground">{desc}</p>
                      </div>
                    </div>
                  ))}
                </RadioGroup>

                {openapi.mode === "upload" && (
                  <div className="mt-2 space-y-2">
                    <Label htmlFor="openapi-spec-file" className="sr-only">OpenAPI spec file</Label>
                    <input
                      ref={fileInputRef}
                      type="file"
                      id="openapi-spec-file"
                      className="sr-only"
                      tabIndex={-1}
                      accept=".json,.yaml,.yml,application/json,application/yaml"
                      disabled={disabled}
                      onChange={(e) => {
                        const file = e.target.files?.[0] ?? null
                        props.onOpenApiChange?.({ ...openapi, file })
                      }}
                    />
                    {openapi.file === null ? (
                      <Button
                        id="openapi-spec-choose"
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={disabled}
                        onClick={() => fileInputRef.current?.click()}
                      >
                        <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                        Choose file
                      </Button>
                    ) : (
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm">{openapi.file.name}</span>
                        <span className="text-xs text-muted-foreground">{formatFileSize(openapi.file.size)}</span>
                        <Button
                          id="openapi-spec-remove"
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={disabled}
                          onClick={() => {
                            if (fileInputRef.current) fileInputRef.current.value = ""
                            props.onOpenApiChange?.({ ...openapi, file: null })
                          }}
                        >
                          Remove File
                        </Button>
                      </div>
                    )}
                    {fileError ? (
                      <p className="text-sm" style={{ color: "var(--ds-high)" }}>{fileError}</p>
                    ) : openapiError ? (
                      <p className="text-sm text-destructive mt-1">{openapiError}</p>
                    ) : null}
                  </div>
                )}

                {openapi.mode === "url" && (
                  <div className="mt-2">
                    <Label htmlFor="openapi-spec-url" className="text-xs">OpenAPI spec URL</Label>
                    <Input
                      id="openapi-spec-url"
                      type="url"
                      className="mt-1 font-mono"
                      placeholder="https://api.example.com/openapi.json"
                      value={openapi.url}
                      disabled={disabled}
                      onChange={(e) => props.onOpenApiChange?.({ ...openapi, url: e.target.value })}
                    />
                    {openapiError && (
                      <p className="text-sm text-destructive mt-1">{openapiError}</p>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
          {/* D-18: ports_ssh has no backend counterpart, so no field for it
              is rendered here. See backlog item 999.106 before adding one. */}
        </Card>
      </CollapsibleContent>
    </Collapsible>
  )
}
