import { ChevronDown } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Card } from "@/components/ui/card"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import type { AdvancedScanFields } from "@/types/api"
import type { ReportDetailsErrors, ReportDetailsValues } from "@/lib/report-details"

/**
 * Phase 250 / PARITY-10 (D-02, A-03, UI-SPEC UI-2): per-scan "Report details".
 * Closed by default; blank fields send nothing, so an untouched form submits
 * today's body. Data Classification lives here (moved out of AdvancedPanel) and
 * still writes `advanced.data_classification`.
 */
interface ReportDetailsPanelProps {
  values: ReportDetailsValues
  onValuesChange: (next: ReportDetailsValues) => void
  advanced: AdvancedScanFields
  onAdvancedChange: (next: AdvancedScanFields) => void
  errors?: ReportDetailsErrors
  // Controlled open state so Clone can auto-open the section (D-09).
  open: boolean
  onOpenChange: (open: boolean) => void
  disabled?: boolean
}

const TEXTAREA_CLASS = [
  "flex w-full rounded-md border border-input bg-transparent px-3 py-2",
  "text-sm font-mono shadow-sm placeholder:text-muted-foreground",
  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
  "disabled:cursor-not-allowed disabled:opacity-50 resize-none",
].join(" ")

function SetBadge({ show }: { show: boolean }) {
  if (!show) return null
  return (
    <Badge variant="outline" className="text-[var(--ds-accent)] border-[var(--ds-accent)] ml-2">
      Set
    </Badge>
  )
}

export function ReportDetailsPanel({
  values,
  onValuesChange,
  advanced,
  onAdvancedChange,
  errors = {},
  open,
  onOpenChange,
  disabled,
}: ReportDetailsPanelProps) {
  const anySet =
    Object.values(values).some((v) => v.trim().length > 0) || advanced.data_classification !== undefined

  function setField(key: keyof ReportDetailsValues, value: string) {
    onValuesChange({ ...values, [key]: value })
  }

  function setClassification(v: string) {
    onAdvancedChange({ ...advanced, data_classification: v as AdvancedScanFields["data_classification"] })
  }

  return (
    <Collapsible open={open} onOpenChange={onOpenChange} className="mb-6">
      <CollapsibleTrigger className="flex items-center gap-1 text-sm text-muted-foreground hover:text-[var(--ds-accent)] data-[state=open]:text-[var(--ds-accent)]">
        Report details
        <ChevronDown
          className="h-3.5 w-3.5 transition-transform duration-200 data-[state=open]:rotate-180"
          aria-hidden="true"
        />
        {!open && anySet && (
          <Badge variant="outline" className="text-[var(--ds-accent)] border-[var(--ds-accent)] ml-2">
            Set
          </Badge>
        )}
      </CollapsibleTrigger>
      <CollapsibleContent>
        <Card className="mt-2 p-4 space-y-4">
          <div>
            <Label htmlFor="assessment_name" className="text-xs flex items-center">
              Assessment Name
              <SetBadge show={values.name.trim().length > 0} />
            </Label>
            <Input
              id="assessment_name"
              type="text"
              className="mt-1"
              placeholder="Dashboard Scan"
              value={values.name}
              onChange={(e) => setField("name", e.target.value)}
              disabled={disabled}
              aria-describedby="assessment_name-help"
            />
            <p id="assessment_name-help" className="text-xs text-muted-foreground mt-1">
              Shown as the report title.
            </p>
            {errors.name && <p className="text-sm text-destructive mt-1">{errors.name}</p>}
          </div>
          <div>
            <Label htmlFor="assessment_report_owner" className="text-xs flex items-center">
              Report Owner
              <SetBadge show={values.reportOwner.trim().length > 0} />
            </Label>
            <Input
              id="assessment_report_owner"
              type="text"
              className="mt-1"
              placeholder="Dashboard"
              value={values.reportOwner}
              onChange={(e) => setField("reportOwner", e.target.value)}
              disabled={disabled}
              aria-describedby="assessment_report_owner-help"
            />
            <p id="assessment_report_owner-help" className="text-xs text-muted-foreground mt-1">
              Person or team named as the report owner.
            </p>
            {errors.reportOwner && <p className="text-sm text-destructive mt-1">{errors.reportOwner}</p>}
          </div>
          <div>
            <Label htmlFor="assessment_timezone" className="text-xs flex items-center">
              Time Zone
              <SetBadge show={values.timezone.trim().length > 0} />
            </Label>
            <Input
              id="assessment_timezone"
              type="text"
              className="mt-1 font-mono"
              placeholder="UTC"
              value={values.timezone}
              onChange={(e) => setField("timezone", e.target.value)}
              disabled={disabled}
              aria-describedby="assessment_timezone-help"
            />
            <p id="assessment_timezone-help" className="text-xs text-muted-foreground mt-1">
              IANA time zone name, for example America/New_York.
            </p>
            {errors.timezone && <p className="text-sm text-destructive mt-1">{errors.timezone}</p>}
          </div>
          <div>
            <Label htmlFor="assessment_crown_jewels" className="text-xs flex items-center">
              Crown Jewels
              <SetBadge show={values.crownJewels.trim().length > 0} />
            </Label>
            <textarea
              id="assessment_crown_jewels"
              rows={2}
              className={`mt-1 ${TEXTAREA_CLASS}`}
              placeholder="db1.corp.example, 10.0.5.10"
              value={values.crownJewels}
              onChange={(e) => setField("crownJewels", e.target.value)}
              disabled={disabled}
              aria-describedby="assessment_crown_jewels-help"
            />
            <p id="assessment_crown_jewels-help" className="text-xs text-muted-foreground mt-1">
              Systems whose compromise matters most for this engagement. Marked on the exposure map. Comma or
              newline-separated.
            </p>
            {errors.crownJewels && <p className="text-sm text-destructive mt-1">{errors.crownJewels}</p>}
          </div>
          <div>
            <Label className="text-xs flex items-center">
              Data Classification
              <SetBadge show={advanced.data_classification !== undefined} />
            </Label>
            <Select
              value={advanced.data_classification ?? ""}
              onValueChange={setClassification}
              disabled={disabled}
            >
              <SelectTrigger className="mt-1" aria-label="Data Classification">
                <SelectValue placeholder="Confidential" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="public">Public</SelectItem>
                <SelectItem value="internal">Internal</SelectItem>
                <SelectItem value="confidential">Confidential</SelectItem>
                <SelectItem value="regulated">Regulated</SelectItem>
              </SelectContent>
            </Select>
            {errors.dataClassification && (
              <p className="text-sm text-destructive mt-1">{errors.dataClassification}</p>
            )}
          </div>
        </Card>
      </CollapsibleContent>
    </Collapsible>
  )
}
