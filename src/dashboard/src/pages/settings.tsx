import { useEffect, useRef, useState } from "react"
import { Lock, Plus, X } from "lucide-react"
import { fetchApi } from "@/lib/api"
import { formatDateTimeShort } from "@/lib/datetime"
import { useServerSettings } from "@/hooks/useServerSettings"
import type {
  ServerSettingEntry,
  ServerSettingHistoryEntry,
  ServerSettingsPayload,
} from "@/types/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { EmptyStateCard } from "@/components/EmptyStateCard"

// Phase 250 Plan 14 (ADMIN-04; D-13..D-16, A-04, A-07, A-08, UI-8).

// ---------- Copy (UI-SPEC Copywriting Contract, verbatim) ----------

const ENV_NAME_RE = /^[A-Za-z_][A-Za-z0-9_]*$/
const NOTIFY_PREFIX = "QUIRK_NOTIFY_"
const ENV_FORMAT_HINT =
  "This does not look like an environment variable name. Use letters, digits and underscores."
const ENV_PREFIX_ERROR = "Use a name that starts with QUIRK_NOTIFY_."
const ENV_HELPER =
  "Name an environment variable that starts with QUIRK_NOTIFY_. The value never leaves the server."

const TEXTAREA_CLASS = [
  "flex w-full rounded-md border border-input bg-transparent px-3 py-2",
  "text-sm font-mono shadow-sm placeholder:text-muted-foreground",
  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
  "disabled:cursor-not-allowed disabled:opacity-50 resize-none",
].join(" ")

const HELPER_CLASS = "text-xs text-[var(--ds-medium)] mt-1"

function envNameError(v: string): string | null {
  if (!v) return null
  if (!ENV_NAME_RE.test(v)) return ENV_FORMAT_HINT
  if (!v.startsWith(NOTIFY_PREFIX)) return ENV_PREFIX_ERROR
  return null
}

// ---------- Keys, sections and save plumbing ----------

type SectionId = "security" | "sensorPush" | "aliases" | "notifications" | "retention"

const K = {
  internal: "security.allow_internal_targets",
  trusted: "security.trusted_targets",
  cleartext: "security.allow_cleartext_broker_probe",
  jwks: "security.allow_insecure_jwks",
  adcsPassword: "security.allow_insecure_adcs_password",
  requireSensorPush: "security.require_current_sensor_push",
  aliases: "remediation_aliases",
  notifications: "notifications",
  history: "scan.hardware_history_retention_days",
  drift: "scan.hardware_drift_event_retention_days",
} as const

const SECTION_TITLES: Record<SectionId, string> = {
  security: "Target security",
  sensorPush: "Sensor pushes",
  aliases: "Remediation aliases",
  notifications: "Notifications",
  retention: "Hardware data retention",
}

// notifications sub-fields that can carry a field-level 422 (key -> element id)
const NOTIFY_FIELD_IDS: Record<string, string> = {
  "notifications.slack.slack_webhook_env": "notify-slack-env",
  "notifications.email.smtp_password_env": "notify-email-pwenv",
  "notifications.webhook.url_env": "notify-webhook-env",
  "notifications.webhook.hmac_key_env": "notify-webhook-hmac",
}

const FIELD_IDS: Record<string, string> = {
  [K.internal]: "sec-internal",
  [K.trusted]: "sec-trusted",
  [K.cleartext]: "sec-cleartext",
  [K.jwks]: "sec-jwks",
  [K.adcsPassword]: "sec-adcs-password",
  [K.requireSensorPush]: "sensor-push-require",
  [K.history]: "ret-history",
  [K.drift]: "ret-drift",
  ...NOTIFY_FIELD_IDS,
}

const ALIAS_ROW_PREFIX = "alias-row:"
const aliasOldId = (host: string) => `alias-old:${host}`
const aliasErrId = (host: string) => `alias-row-error:${host}`

const SECTION_KEYS: Record<SectionId, string[]> = {
  security: [K.internal, K.trusted, K.cleartext, K.jwks, K.adcsPassword],
  sensorPush: [K.requireSensorPush],
  aliases: [K.aliases],
  notifications: [K.notifications, ...Object.keys(NOTIFY_FIELD_IDS)],
  retention: [K.history, K.drift],
}

const DEFAULT_TEXT: Record<string, string> = {
  [K.internal]: "off",
  [K.trusted]: "empty (any target allowed)",
  [K.cleartext]: "off",
  [K.jwks]: "off",
  [K.adcsPassword]: "off",
  [K.requireSensorPush]: "off",
  [K.aliases]: "no aliases",
  [K.notifications]: "no notifications",
  [K.history]: "180 days",
  [K.drift]: "365 days",
}

interface SectionError {
  banner: string | null
  fields: Record<string, string>
}

async function readDetail(resp: Response): Promise<string> {
  try {
    const body = await resp.json()
    const d = body?.detail
    if (typeof d === "string") return d
    if (Array.isArray(d)) {
      return d.map((x) => x?.msg).filter(Boolean).join("; ") || `HTTP ${resp.status}`
    }
    if (d && typeof d.message === "string") return d.message
  } catch {
    // fall through
  }
  return `HTTP ${resp.status}`
}

interface SectionCtx {
  byKey: Record<string, ServerSettingEntry>
  saving: Record<SectionId, boolean>
  saved: Record<SectionId, boolean>
  errors: Record<SectionId, SectionError | null>
  save: (section: SectionId, changes: Record<string, unknown>) => Promise<void>
  requestClear: (key: string, label: string) => void
}

// ---------- Small shared pieces ----------

function SourceBadge({ id, entry }: { id: string; entry: ServerSettingEntry }) {
  return (
    <>
      {entry.source === "environment" && (
        <Lock className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
      )}
      <Badge id={`${id}-source`} variant="outline" className="text-xs text-foreground">
        {`Source: ${entry.source}`}
      </Badge>
    </>
  )
}

function ClearButton({
  entry,
  label,
  busy,
  ctx,
}: {
  entry: ServerSettingEntry
  label: string
  busy: boolean
  ctx: SectionCtx
}) {
  if (entry.source !== "admin") return null
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      disabled={busy}
      aria-label={`Clear override for ${label}`}
      onClick={() => ctx.requestClear(entry.key, label)}
    >
      Clear override
    </Button>
  )
}

function lockCopy(entry: ServerSettingEntry): string {
  return entry.env_var
    ? `Set by the server environment (${entry.env_var}). Change it there. This page cannot override it.`
    : "Set by a server environment variable. Change it there. This page cannot override it."
}

function Helper({
  id,
  entry,
  children,
}: {
  id: string
  entry: ServerSettingEntry
  children: React.ReactNode
}) {
  return (
    <p id={`${id}-help`} className={HELPER_CLASS}>
      {entry.source === "environment" ? lockCopy(entry) : children}
    </p>
  )
}

function FieldError({ id, message }: { id: string; message: string | undefined }) {
  if (!message) return null
  return (
    <p id={`${id}-error`} className="text-sm text-destructive mt-1">
      {message}
    </p>
  )
}

function describedBy(id: string, error: string | undefined): string {
  return `${id}-source ${id}-help${error ? ` ${id}-error` : ""}`
}

function sectionHeadingId(section: SectionId): string {
  return `${section}-heading`
}

function sectionOfKey(key: string): SectionId | null {
  for (const sec of Object.keys(SECTION_KEYS) as SectionId[]) {
    if (SECTION_KEYS[sec].includes(key)) return sec
  }
  return null
}

function SectionFooter({
  section,
  label,
  dirty,
  ctx,
  onSave,
}: {
  section: SectionId
  label: string
  dirty: boolean
  ctx: SectionCtx
  onSave: () => void
}) {
  const saving = ctx.saving[section]
  const err = ctx.errors[section]
  return (
    <>
      {err?.banner && (
        <div
          id={`${section}-banner`}
          tabIndex={-1}
          className="rounded-md border px-4 py-3 text-sm text-destructive mt-4"
          style={{ borderColor: "hsl(var(--destructive))" }}
          role="alert"
        >
          {err.banner}
        </div>
      )}
      <div className="flex items-center justify-between mt-4">
        <span role="status" className="text-sm text-foreground">
          {ctx.saved[section] && !dirty ? "Saved." : ""}
        </span>
        <Button
          type="button"
          variant="default"
          aria-disabled={!dirty || saving ? true : undefined}
          className={!dirty || saving ? "opacity-50 cursor-not-allowed" : undefined}
          onClick={() => {
            // aria-disabled (not disabled) keeps focus on this button after a save (UI-10).
            if (!dirty || saving) return
            onSave()
          }}
        >
          {saving ? "Saving..." : label}
        </Button>
      </div>
    </>
  )
}

function SectionHead({
  title,
  description,
  badge,
  section,
}: {
  title: string
  description: string
  badge?: React.ReactNode
  section?: SectionId
}) {
  return (
    <>
      <div className="flex items-center gap-2">
        <h2
          id={section ? sectionHeadingId(section) : undefined}
          tabIndex={section ? -1 : undefined}
          className="text-base font-semibold"
        >
          {title}
        </h2>
        {badge}
      </div>
      <p className="text-sm text-muted-foreground mt-1">{description}</p>
    </>
  )
}

/** Derive-state-during-render: reset a draft when its loaded key changes. */
function useDraft<T>(loaded: T, key: string): [T, (v: T) => void] {
  const [prevKey, setPrevKey] = useState(key)
  const [draft, setDraft] = useState<T>(loaded)
  if (prevKey !== key) {
    setPrevKey(key)
    setDraft(loaded)
  }
  return [draft, setDraft]
}

/**
 * Per-field variant: when one loaded key changes (e.g. after Clear override),
 * only that field resets, so unsaved edits to the other keys survive (UI-2).
 */
function useFieldDraft<T extends Record<string, unknown>>(
  loaded: T,
  keys: Record<keyof T, string>,
): [T, (v: T) => void] {
  const [prevKeys, setPrevKeys] = useState(keys)
  const [draft, setDraft] = useState<T>(loaded)
  const changed = (Object.keys(keys) as Array<keyof T>).filter((f) => prevKeys[f] !== keys[f])
  if (changed.length > 0) {
    setPrevKeys(keys)
    const next = { ...draft }
    for (const f of changed) next[f] = loaded[f]
    setDraft(next)
  }
  return [draft, setDraft]
}

function keyState(ctx: SectionCtx, key: string): string {
  return JSON.stringify([ctx.byKey[key]?.value, ctx.byKey[key]?.source])
}

function sectionKey(ctx: SectionCtx, keys: string[]): string {
  return JSON.stringify(keys.map((k) => [ctx.byKey[k]?.value, ctx.byKey[k]?.source]))
}

// ---------- Section 1: Target security ----------

function splitList(text: string): string[] {
  return text
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function SecuritySection({ ctx }: { ctx: SectionCtx }) {
  const e = ctx.byKey
  const loaded = {
    internal: Boolean(e[K.internal]?.value),
    cleartext: Boolean(e[K.cleartext]?.value),
    jwks: Boolean(e[K.jwks]?.value),
    adcsPassword: Boolean(e[K.adcsPassword]?.value),
    trusted: Array.isArray(e[K.trusted]?.value) ? (e[K.trusted].value as string[]).join(", ") : "",
  }
  const [draft, setDraft] = useFieldDraft(loaded, {
    internal: keyState(ctx, K.internal),
    cleartext: keyState(ctx, K.cleartext),
    jwks: keyState(ctx, K.jwks),
    adcsPassword: keyState(ctx, K.adcsPassword),
    trusted: keyState(ctx, K.trusted),
  })
  const [confirm, setConfirm] = useState<string[] | null>(null)
  const busy = ctx.saving.security
  const errs = ctx.errors.security?.fields ?? {}

  const changes: Record<string, unknown> = {}
  const lines: string[] = []
  if (e[K.internal] && e[K.internal].source !== "environment" && draft.internal !== loaded.internal) {
    changes[K.internal] = draft.internal
    if (draft.internal) lines.push("Allow internal targets: off → on")
  }
  if (e[K.cleartext] && e[K.cleartext].source !== "environment" && draft.cleartext !== loaded.cleartext) {
    changes[K.cleartext] = draft.cleartext
    if (draft.cleartext) lines.push("Allow cleartext broker probes: off → on")
  }
  if (e[K.jwks] && e[K.jwks].source !== "environment" && draft.jwks !== loaded.jwks) {
    changes[K.jwks] = draft.jwks
    if (draft.jwks) lines.push("Allow JWKS without certificate checks: off → on")
  }
  if (e[K.adcsPassword] && e[K.adcsPassword].source !== "environment" && draft.adcsPassword !== loaded.adcsPassword) {
    changes[K.adcsPassword] = draft.adcsPassword
    if (draft.adcsPassword) lines.push("Send the AD CS password without verified TLS: off → on")
  }
  const draftTrusted = splitList(draft.trusted)
  const loadedTrusted = splitList(loaded.trusted)
  if (
    e[K.trusted] &&
    e[K.trusted].source !== "environment" &&
    JSON.stringify(draftTrusted) !== JSON.stringify(loadedTrusted)
  ) {
    changes[K.trusted] = draftTrusted
    if (loadedTrusted.length > 0 && draftTrusted.length === 0) {
      lines.push("Trusted targets: list cleared (any target allowed)")
    }
  }
  const dirty = Object.keys(changes).length > 0

  function onSave() {
    if (lines.length > 0) setConfirm(lines)
    else void ctx.save("security", changes)
  }

  const switches: Array<{
    key: string
    id: string
    label: string
    field: "internal" | "cleartext" | "jwks" | "adcsPassword"
    help: string
  }> = [
    {
      key: K.internal,
      id: "sec-internal",
      label: "Allow internal targets",
      field: "internal",
      help: "Lets the JWT, OpenAPI, SAML and fuzzing probes reach internal and loopback addresses. Turn on only when this server scans your own network. The cloud metadata address stays blocked.",
    },
    {
      key: K.cleartext,
      id: "sec-cleartext",
      label: "Allow cleartext broker probes",
      field: "cleartext",
      help: "Lets broker management probes use plain HTTP, and Redis without certificate checks. Anything those probes send can be read on the network.",
    },
    {
      key: K.jwks,
      id: "sec-jwks",
      label: "Allow JWKS without certificate checks",
      field: "jwks",
      help: "Turns off certificate checks when fetching JWKS keys. Each such fetch is reported as a HIGH finding. Use only for internal endpoints with self-signed certificates.",
    },
    {
      key: K.adcsPassword,
      id: "sec-adcs-password",
      label: "Send the AD CS password without verified TLS",
      field: "adcsPassword",
      help: "Allows plain LDAP and unverified certificates when a scan logs in to AD CS. The password can then be read or intercepted on the network. For a private CA, set the CA certificate file on the connector instead.",
    },
  ]
  const trusted = e[K.trusted]

  return (
    <Card className="p-4">
      <SectionHead
        title="Target security"
        section="security"
        description="Controls which hosts scans may reach and which unsafe connections probes may make."
      />
      <div className="space-y-4 mt-4">
        {switches.map((s) => {
          const entry = e[s.key]
          if (!entry) return null
          const locked = entry.source === "environment"
          return (
            <div key={s.key}>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Label htmlFor={s.id}>{s.label}</Label>
                  <SourceBadge id={s.id} entry={entry} />
                  <ClearButton entry={entry} label={s.label} busy={busy} ctx={ctx} />
                </div>
                <Switch
                  id={s.id}
                  checked={draft[s.field]}
                  disabled={locked || busy}
                  aria-describedby={describedBy(s.id, errs[s.key])}
                  onCheckedChange={(v) => setDraft({ ...draft, [s.field]: v })}
                />
              </div>
              <Helper id={s.id} entry={entry}>
                {s.help}
              </Helper>
              <FieldError id={s.id} message={errs[s.key]} />
            </div>
          )
        })}
        {trusted && (
          <div>
            <div className="flex items-center gap-2">
              <Label htmlFor="sec-trusted">Trusted targets</Label>
              <SourceBadge id="sec-trusted" entry={trusted} />
              <ClearButton entry={trusted} label="Trusted targets" busy={busy} ctx={ctx} />
            </div>
            <textarea
              id="sec-trusted"
              rows={3}
              className={`${TEXTAREA_CLASS} mt-2`}
              placeholder="10.0.0.0/8, scan.corp.example"
              value={draft.trusted}
              disabled={trusted.source === "environment" || busy}
              aria-invalid={errs[K.trusted] ? true : undefined}
              aria-describedby={describedBy("sec-trusted", errs[K.trusted])}
              onChange={(ev) => setDraft({ ...draft, trusted: ev.target.value })}
            />
            <Helper id="sec-trusted" entry={trusted}>
              Only these hosts and ranges can be scanned, from the dashboard and the CLI. Leave empty to allow any target. Exact hosts, IPs and CIDR ranges; no wildcards.
            </Helper>
            <FieldError id="sec-trusted" message={errs[K.trusted]} />
          </div>
        )}
      </div>
      <SectionFooter
        section="security"
        label="Save Target Security"
        dirty={dirty}
        ctx={ctx}
        onSave={onSave}
      />
      <Dialog open={confirm !== null} onOpenChange={(open) => !open && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Loosen target security?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            These changes let scans reach more hosts or skip certificate checks:
          </p>
          <ul className="space-y-1">
            {(confirm ?? []).map((l) => (
              <li key={l} className="text-sm text-[var(--ds-high)]">
                {l}
              </li>
            ))}
          </ul>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirm(null)}>
              Go Back
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirm(null)
                void ctx.save("security", changes)
              }}
            >
              Save Changes
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}

// ---------- Section 1b: Sensor pushes ----------

function SensorPushSection({ ctx }: { ctx: SectionCtx }) {
  const entry = ctx.byKey[K.requireSensorPush]
  const loaded = Boolean(entry?.value)
  const [draft, setDraft] = useDraft(loaded, keyState(ctx, K.requireSensorPush))
  if (!entry) return null
  const id = FIELD_IDS[K.requireSensorPush]
  const label = "Require current sensor pushes"
  const busy = ctx.saving.sensorPush
  const err = ctx.errors.sensorPush?.fields[K.requireSensorPush]
  const locked = entry.source === "environment"
  const changes: Record<string, unknown> = {}
  if (!locked && draft !== loaded) changes[K.requireSensorPush] = draft

  return (
    <Card className="p-4">
      <SectionHead
        title="Sensor pushes"
        section="sensorPush"
        description="Controls which sensor pushes and imports this console accepts."
      />
      <div className="space-y-4 mt-4">
        <div>
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Label htmlFor={id}>{label}</Label>
              <SourceBadge id={id} entry={entry} />
              <ClearButton entry={entry} label={label} busy={busy} ctx={ctx} />
            </div>
            <Switch
              id={id}
              checked={draft}
              disabled={locked || busy}
              aria-describedby={describedBy(id, err)}
              onCheckedChange={(v) => setDraft(v)}
            />
          </div>
          <Helper id={id} entry={entry}>
            Refuse sensor pushes and .qpush imports that do not carry the per-sensor push value, even from a sensor that has never sent one. Off by default.
          </Helper>
          <FieldError id={id} message={err} />
        </div>
      </div>
      <SectionFooter
        section="sensorPush"
        label="Save Sensor Pushes"
        dirty={Object.keys(changes).length > 0}
        ctx={ctx}
        onSave={() => void ctx.save("sensorPush", changes)}
      />
    </Card>
  )
}

// ---------- Section 2: Remediation aliases ----------

interface AliasRow {
  rid: number
  old: string
  cur: string
}
let aliasSeq = 0

function aliasRowsFrom(value: unknown): AliasRow[] {
  if (!value || typeof value !== "object") return []
  return Object.entries(value as Record<string, string>).map(([old, cur]) => ({
    rid: ++aliasSeq,
    old,
    cur: String(cur),
  }))
}

function aliasMap(rows: AliasRow[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const r of rows) {
    const o = r.old.trim()
    if (o) out[o] = r.cur.trim()
  }
  return out
}

function sortedJson(m: Record<string, string>): string {
  return JSON.stringify(Object.entries(m).sort(([a], [b]) => (a < b ? -1 : 1)))
}

function AliasSection({ ctx }: { ctx: SectionCtx }) {
  const entry = ctx.byKey[K.aliases]
  const [rows, setRows] = useDraft<AliasRow[]>(
    aliasRowsFrom(entry?.value),
    sectionKey(ctx, SECTION_KEYS.aliases),
  )
  if (!entry) return null
  const locked = entry.source === "environment"
  const busy = ctx.saving.aliases
  const loadedMap = (entry.value && typeof entry.value === "object"
    ? entry.value
    : {}) as Record<string, string>
  const next = aliasMap(rows)
  const rowErrs = ctx.errors.aliases?.fields ?? {}
  const dirty = sortedJson(next) !== sortedJson(loadedMap)

  function update(rid: number, patch: Partial<AliasRow>) {
    setRows(rows.map((r) => (r.rid === rid ? { ...r, ...patch } : r)))
  }

  return (
    <Card className="p-4">
      <SectionHead
        title="Remediation aliases"
        section="aliases"
        description="Map a host's old name or address to its current one."
        badge={
          <>
            <SourceBadge id="aliases" entry={entry} />
            <ClearButton entry={entry} label="Remediation aliases" busy={busy} ctx={ctx} />
          </>
        }
      />
      <p id="aliases-help" className={HELPER_CLASS}>
        {locked
          ? lockCopy(entry)
          : "Use this when a host was renamed or readdressed, so findings on it are matched across scans. One hop only: a current host cannot also be an old host."}
      </p>
      <div className="space-y-2 mt-4" aria-describedby="aliases-source aliases-help">
        {rows.length === 0 && (
          <p data-a11y-empty="settings" className="text-xs text-[var(--ds-medium)]">
            No aliases. Add one when a host changes name or address between scans.
          </p>
        )}
        {rows.map((r, i) => {
          const rowErr = rowErrs[`${ALIAS_ROW_PREFIX}${r.old.trim()}`]
          return (
          <div key={r.rid}>
          <div className="grid grid-cols-[1fr_auto_1fr_auto] gap-2 items-center">
            <Input
              id={aliasOldId(r.old.trim())}
              className="font-mono"
              aria-invalid={rowErr ? true : undefined}
              aria-describedby={rowErr ? aliasErrId(r.old.trim()) : undefined}
              aria-label={`Old host, row ${i + 1}`}
              placeholder="old-name.corp.example"
              value={r.old}
              disabled={locked || busy}
              onChange={(ev) => update(r.rid, { old: ev.target.value })}
            />
            <span aria-hidden="true">→</span>
            <Input
              className="font-mono"
              aria-label={`Current host, row ${i + 1}`}
              placeholder="new-name.corp.example"
              value={r.cur}
              disabled={locked || busy}
              onChange={(ev) => update(r.rid, { cur: ev.target.value })}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              disabled={locked || busy}
              aria-label={r.old.trim() ? `Remove alias ${r.old.trim()}` : "Remove empty alias row"}
              onClick={() => setRows(rows.filter((x) => x.rid !== r.rid))}
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
          {rowErr && (
            <p id={aliasErrId(r.old.trim())} className="text-sm text-destructive mt-1">
              {rowErr}
            </p>
          )}
          </div>
          )
        })}
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={locked || busy}
          onClick={() => setRows([...rows, { rid: ++aliasSeq, old: "", cur: "" }])}
        >
          <Plus className="h-4 w-4 mr-1" aria-hidden="true" />
          Add alias
        </Button>
      </div>
      <SectionFooter
        section="aliases"
        label="Save Aliases"
        dirty={dirty && !locked}
        ctx={ctx}
        onSave={() => void ctx.save("aliases", { [K.aliases]: next })}
      />
    </Card>
  )
}

// ---------- Section 3: Notifications ----------

interface NotifyDraft {
  floor: string
  lifecycle: boolean
  slackOn: boolean
  slackEnv: string
  slackBase: string
  emailOn: boolean
  host: string
  port: string
  from: string
  recipients: string
  user: string
  pwEnv: string
  ssl: boolean
  emailTimeout: string
  hookOn: boolean
  hookEnv: string
  hmacEnv: string
  hookTimeout: string
}

function str(v: unknown): string {
  return v === undefined || v === null ? "" : String(v)
}

function notifyFrom(value: unknown): NotifyDraft {
  const v = (value && typeof value === "object" ? value : {}) as Record<string, unknown>
  const obj = (k: string) =>
    v[k] && typeof v[k] === "object" ? (v[k] as Record<string, unknown>) : null
  const s = obj("slack")
  const m = obj("email")
  const w = obj("webhook")
  const rec = m?.recipients
  return {
    floor: str(v.trigger_score_floor),
    lifecycle: Boolean(v.notify_on_hardware_lifecycle),
    slackOn: s !== null,
    slackEnv: str(s?.slack_webhook_env),
    slackBase: str(s?.dashboard_base_url),
    emailOn: m !== null,
    host: str(m?.smtp_host),
    port: str(m?.smtp_port),
    from: str(m?.smtp_from),
    recipients: Array.isArray(rec) ? rec.join(", ") : str(rec),
    user: str(m?.smtp_user),
    pwEnv: str(m?.smtp_password_env),
    ssl: Boolean(m?.use_ssl),
    emailTimeout: str(m?.timeout_seconds),
    hookOn: w !== null,
    hookEnv: str(w?.url_env),
    hmacEnv: str(w?.hmac_key_env),
    hookTimeout: str(w?.timeout_seconds),
  }
}

const INTERNAL_LINE = "Internal hosts: allowed by config.yaml"
const INTERNAL_HELPER =
  "Set in config.yaml only. This lets the channel reach loopback and private addresses; cloud-metadata and link-local addresses are refused when the destination is checked before sending."
const INTERNAL_NOTICE =
  "Saving here replaces the notifications block from config.yaml. Channels saved on this page cannot reach internal hosts. To keep internal delivery, edit config.yaml instead."

// Read-only: allow_internal is server policy, set in config.yaml only. It is
// kept outside NotifyDraft so notifyBuild can never send it.
function notifyInternal(value: unknown): { slack: boolean; email: boolean; webhook: boolean } {
  const v = (value && typeof value === "object" ? value : {}) as Record<string, unknown>
  const flag = (k: string) => {
    const c = v[k]
    return !!c && typeof c === "object" && (c as Record<string, unknown>).allow_internal === true
  }
  return { slack: flag("slack"), email: flag("email"), webhook: flag("webhook") }
}

function InternalLine({ ch }: { ch: string }) {
  return (
    <div id={`notify-${ch}-internal`}>
      <p className="text-sm text-foreground">{INTERNAL_LINE}</p>
      <p className={HELPER_CLASS}>{INTERNAL_HELPER}</p>
    </div>
  )
}

function notifyBuild(d: NotifyDraft): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  const put = (o: Record<string, unknown>, k: string, v: string, num = false) => {
    const t = v.trim()
    if (t !== "") o[k] = num ? Number(t) : t
  }
  put(out, "trigger_score_floor", d.floor, true)
  out.notify_on_hardware_lifecycle = d.lifecycle
  if (d.slackOn) {
    const s: Record<string, unknown> = {}
    put(s, "slack_webhook_env", d.slackEnv)
    put(s, "dashboard_base_url", d.slackBase)
    out.slack = s
  }
  if (d.emailOn) {
    const m: Record<string, unknown> = {}
    put(m, "smtp_host", d.host)
    put(m, "smtp_port", d.port, true)
    put(m, "smtp_from", d.from)
    const rec = splitList(d.recipients)
    if (rec.length) m.recipients = rec
    put(m, "smtp_user", d.user)
    put(m, "smtp_password_env", d.pwEnv)
    m.use_ssl = d.ssl
    put(m, "timeout_seconds", d.emailTimeout, true)
    out.email = m
  }
  if (d.hookOn) {
    const w: Record<string, unknown> = {}
    put(w, "url_env", d.hookEnv)
    put(w, "hmac_key_env", d.hmacEnv)
    put(w, "timeout_seconds", d.hookTimeout, true)
    out.webhook = w
  }
  return out
}

function TextField({
  id,
  label,
  value,
  onChange,
  disabled,
  type = "text",
  placeholder,
  mono,
  helper,
  error,
  serverError,
  min,
  max,
}: {
  id: string
  label: string
  value: string
  onChange: (v: string) => void
  disabled: boolean
  type?: string
  placeholder?: string
  mono?: boolean
  helper?: string
  error?: string | null
  /** A server 422 for this field: destructive token, not the amber client hint. */
  serverError?: string | null
  min?: number
  max?: number
}) {
  const shown = serverError ?? error
  const desc = [helper ? `${id}-help` : "", shown ? `${id}-error` : ""].filter(Boolean).join(" ")
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type={type}
        className={`mt-1${mono ? " font-mono" : ""}`}
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        min={min}
        max={max}
        step={type === "number" ? 1 : undefined}
        aria-invalid={shown ? true : undefined}
        aria-describedby={desc || undefined}
        onChange={(ev) => onChange(ev.target.value)}
      />
      {helper && (
        <p id={`${id}-help`} className={HELPER_CLASS}>
          {helper}
        </p>
      )}
      {serverError ? (
        <p id={`${id}-error`} className="text-sm text-destructive mt-1">
          {serverError}
        </p>
      ) : error ? (
        <p id={`${id}-error`} className="text-xs text-[var(--ds-high)] mt-1">
          {error}
        </p>
      ) : null}
    </div>
  )
}

function NotificationsSection({ ctx }: { ctx: SectionCtx }) {
  const entry = ctx.byKey[K.notifications]
  const loaded = notifyFrom(entry?.value)
  const internal = notifyInternal(entry?.value)
  const [d, setD] = useDraft(loaded, sectionKey(ctx, [K.notifications]))
  if (!entry) return null
  const fromYaml = entry.source === "config.yaml"
  const anyInternal = fromYaml && (internal.slack || internal.email || internal.webhook)
  const locked = entry.source === "environment"
  const busy = ctx.saving.notifications
  const off = locked || busy
  const serverErrs = ctx.errors.notifications?.fields ?? {}
  const set = (patch: Partial<NotifyDraft>) => setD({ ...d, ...patch })
  const built = notifyBuild(d)
  const dirty = JSON.stringify(built) !== JSON.stringify(notifyBuild(loaded)) && !locked

  const envField = (
    id: string,
    label: string,
    key: string,
    value: string,
    onChange: (v: string) => void,
    placeholder: string,
  ) => (
    <TextField
      id={id}
      label={label}
      value={value}
      onChange={onChange}
      disabled={off}
      mono
      placeholder={placeholder}
      helper={ENV_HELPER}
      error={envNameError(value.trim())}
      serverError={serverErrs[key]}
    />
  )

  return (
    <Card className="p-4">
      <SectionHead
        title="Notifications"
        section="notifications"
        description="Where change alerts are sent. Secrets stay in server environment variables; this page stores only their names."
        badge={
          <>
            <SourceBadge id="notifications" entry={entry} />
            <ClearButton entry={entry} label="Notifications" busy={busy} ctx={ctx} />
          </>
        }
      />
      {locked && (
        <p id="notifications-help" className={HELPER_CLASS}>
          {lockCopy(entry)}
        </p>
      )}
      <div className="space-y-4 mt-4">
        <div>
          <TextField
            id="notify-floor"
            label="Score drop that triggers a notification"
            type="number"
            max={0}
            value={d.floor}
            disabled={off}
            onChange={(v) => set({ floor: v })}
            helper="Enter a negative number. -5 sends an alert when the score drops by more than 5 points."
          />
        </div>
        <div className="flex items-center justify-between">
          <Label htmlFor="notify-lifecycle">Notify on hardware lifecycle changes</Label>
          <Switch
            id="notify-lifecycle"
            checked={d.lifecycle}
            disabled={off}
            onCheckedChange={(v) => set({ lifecycle: v })}
          />
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <Label htmlFor="notify-slack-on">Slack</Label>
            <Switch id="notify-slack-on" checked={d.slackOn} disabled={off} onCheckedChange={(v) => set({ slackOn: v })} />
          </div>
          {d.slackOn && (
            <div className="pl-11 space-y-3">
              {fromYaml && internal.slack && <InternalLine ch="slack" />}
              {envField("notify-slack-env", "Webhook URL env var", "notifications.slack.slack_webhook_env", d.slackEnv, (v) => set({ slackEnv: v }), "QUIRK_NOTIFY_SLACK_WEBHOOK")}
              <TextField id="notify-slack-base" label="Dashboard base URL" type="url" value={d.slackBase} disabled={off} onChange={(v) => set({ slackBase: v })} placeholder="https://quirk.corp.example" />
            </div>
          )}
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <Label htmlFor="notify-email-on">Email</Label>
            <Switch id="notify-email-on" checked={d.emailOn} disabled={off} onCheckedChange={(v) => set({ emailOn: v })} />
          </div>
          {d.emailOn && (
            <div className="pl-11 space-y-3">
              {fromYaml && internal.email && <InternalLine ch="email" />}
              <TextField id="notify-email-host" label="SMTP host" value={d.host} disabled={off} onChange={(v) => set({ host: v })} placeholder="smtp.corp.example" />
              <TextField id="notify-email-port" label="SMTP port" type="number" min={1} value={d.port} disabled={off} onChange={(v) => set({ port: v })} placeholder="587" />
              <TextField id="notify-email-from" label="From address" value={d.from} disabled={off} onChange={(v) => set({ from: v })} placeholder="quirk@corp.example" />
              <div>
                <Label htmlFor="notify-email-rcpt">Recipients</Label>
                <textarea
                  id="notify-email-rcpt"
                  rows={2}
                  className={`${TEXTAREA_CLASS} mt-1`}
                  value={d.recipients}
                  disabled={off}
                  placeholder="secops@corp.example, ciso@corp.example"
                  aria-describedby="notify-email-rcpt-help"
                  onChange={(ev) => set({ recipients: ev.target.value })}
                />
                <p id="notify-email-rcpt-help" className={HELPER_CLASS}>
                  Separate addresses with commas or new lines.
                </p>
              </div>
              <TextField id="notify-email-user" label="SMTP username" value={d.user} disabled={off} onChange={(v) => set({ user: v })} />
              {envField("notify-email-pwenv", "SMTP password env var", "notifications.email.smtp_password_env", d.pwEnv, (v) => set({ pwEnv: v }), "QUIRK_NOTIFY_SMTP_PASSWORD")}
              <div className="flex items-center justify-between">
                <Label htmlFor="notify-email-ssl">Use SSL</Label>
                <Switch id="notify-email-ssl" checked={d.ssl} disabled={off} onCheckedChange={(v) => set({ ssl: v })} />
              </div>
              <TextField id="notify-email-timeout" label="Timeout (seconds)" type="number" min={1} value={d.emailTimeout} disabled={off} onChange={(v) => set({ emailTimeout: v })} placeholder="10" />
            </div>
          )}
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <Label htmlFor="notify-hook-on">Webhook</Label>
            <Switch id="notify-hook-on" checked={d.hookOn} disabled={off} onCheckedChange={(v) => set({ hookOn: v })} />
          </div>
          {d.hookOn && (
            <div className="pl-11 space-y-3">
              {fromYaml && internal.webhook && <InternalLine ch="webhook" />}
              {envField("notify-webhook-env", "Webhook URL env var", "notifications.webhook.url_env", d.hookEnv, (v) => set({ hookEnv: v }), "QUIRK_NOTIFY_WEBHOOK_URL")}
              {envField("notify-webhook-hmac", "HMAC key env var", "notifications.webhook.hmac_key_env", d.hmacEnv, (v) => set({ hmacEnv: v }), "QUIRK_NOTIFY_WEBHOOK_HMAC_KEY")}
              <TextField id="notify-webhook-timeout" label="Timeout (seconds)" type="number" min={1} value={d.hookTimeout} disabled={off} onChange={(v) => set({ hookTimeout: v })} placeholder="10" />
            </div>
          )}
        </div>

        {!d.slackOn && !d.emailOn && !d.hookOn && (
          <p className="text-xs text-[var(--ds-medium)]">
            No channels are on. Turn one on to receive change alerts.
          </p>
        )}
      </div>
      {anyInternal && (
        <p
          id="notifications-internal-notice"
          role="note"
          className="rounded-md border border-[var(--ds-border)] px-4 py-3 text-sm text-foreground mt-4"
        >
          {INTERNAL_NOTICE}
        </p>
      )}
      <SectionFooter
        section="notifications"
        label="Save Notifications"
        dirty={dirty}
        ctx={ctx}
        onSave={() => void ctx.save("notifications", { [K.notifications]: built })}
      />
    </Card>
  )
}

// ---------- Section 4: Hardware data retention ----------

function RetentionSection({ ctx }: { ctx: SectionCtx }) {
  const e = ctx.byKey
  const loaded = { history: str(e[K.history]?.value), drift: str(e[K.drift]?.value) }
  const [d, setD] = useFieldDraft(loaded, {
    history: keyState(ctx, K.history),
    drift: keyState(ctx, K.drift),
  })
  const busy = ctx.saving.retention
  const errs = ctx.errors.retention?.fields ?? {}
  const rows = [
    { key: K.history, id: "ret-history", field: "history" as const, label: "Hardware history (days)", help: "Default 180 days." },
    { key: K.drift, id: "ret-drift", field: "drift" as const, label: "Hardware drift events (days)", help: "Default 365 days." },
  ]
  const changes: Record<string, unknown> = {}
  for (const r of rows) {
    const entry = e[r.key]
    if (entry && entry.source !== "environment" && d[r.field].trim() !== "" && d[r.field] !== loaded[r.field]) {
      changes[r.key] = Number(d[r.field])
    }
  }
  return (
    <Card className="p-4">
      <SectionHead
        title="Hardware data retention"
        section="retention"
        description="How long hardware records are kept before they are removed."
      />
      <div className="space-y-4 mt-4">
        {rows.map((r) => {
          const entry = e[r.key]
          if (!entry) return null
          return (
            <div key={r.key}>
              <div className="flex items-center gap-2">
                <Label htmlFor={r.id}>{r.label}</Label>
                <SourceBadge id={r.id} entry={entry} />
                <ClearButton entry={entry} label={r.label} busy={busy} ctx={ctx} />
              </div>
              <Input
                id={r.id}
                type="number"
                min={1}
                step={1}
                className="mt-2"
                value={d[r.field]}
                disabled={entry.source === "environment" || busy}
                aria-invalid={errs[r.key] ? true : undefined}
                aria-describedby={describedBy(r.id, errs[r.key])}
                onChange={(ev) => setD({ ...d, [r.field]: ev.target.value })}
              />
              <Helper id={r.id} entry={entry}>
                {r.help}
              </Helper>
              <FieldError id={r.id} message={errs[r.key]} />
            </div>
          )
        })}
      </div>
      <SectionFooter
        section="retention"
        label="Save Retention"
        dirty={Object.keys(changes).length > 0}
        ctx={ctx}
        onSave={() => void ctx.save("retention", changes)}
      />
    </Card>
  )
}

// ---------- Sections 5 and 6 ----------

function showValue(v: unknown): string {
  return v === null || v === undefined ? "—" : JSON.stringify(v)
}

function HistorySection({
  entries,
  loadFailed,
}: {
  entries: ServerSettingHistoryEntry[]
  loadFailed: boolean
}) {
  return (
    <Card className="p-4">
      <SectionHead
        title="Change history"
        description="Every change made on this page. Secret values are never recorded."
      />
      <div className="mt-4">
        {loadFailed ? (
          <p role="status" className="text-sm text-muted-foreground">
            Change history could not be loaded.
          </p>
        ) : entries.length === 0 ? (
          <p data-a11y-empty="settings-history" className="text-sm text-muted-foreground">
            No changes yet. Changes made on this page appear here.
          </p>
        ) : (
          <div className="rounded-md border border-border">
            <Table>
              <caption className="sr-only">Server settings change history</caption>
              <TableHeader>
                <TableRow>
                  <TableHead className="text-xs font-semibold">When</TableHead>
                  <TableHead className="text-xs font-semibold">Setting</TableHead>
                  <TableHead className="text-xs font-semibold">Old value</TableHead>
                  <TableHead className="text-xs font-semibold">New value</TableHead>
                  <TableHead className="text-xs font-semibold">Changed by</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {entries.map((h, i) => (
                  <TableRow key={`${h.when}-${h.key}-${i}`}>
                    <TableCell className="text-xs py-2">{formatDateTimeShort(h.when)}</TableCell>
                    <TableCell className="font-mono text-xs break-all py-2">{h.key}</TableCell>
                    <TableCell className="font-mono text-xs break-all py-2">{showValue(h.old_value)}</TableCell>
                    <TableCell className="font-mono text-xs break-all py-2">{showValue(h.new_value)}</TableCell>
                    <TableCell className="font-mono text-xs break-all py-2">{h.changed_by}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        {entries.length >= 50 && (
          <p className="text-xs text-muted-foreground mt-2">Showing the 50 most recent changes.</p>
        )}
      </div>
    </Card>
  )
}

function YamlOnlySection({ items }: { items: ServerSettingsPayload["yaml_only"] }) {
  return (
    <Card className="p-4">
      <SectionHead
        title="Set in config.yaml only"
        description="These settings have no control here. Change them in config.yaml on the server."
      />
      <dl className="space-y-3 mt-4 text-sm">
        {items.map((i) => (
          <div key={i.key}>
            <dt className="font-mono">{i.key}</dt>
            <dd className="text-muted-foreground">{i.reason}</dd>
          </div>
        ))}
      </dl>
    </Card>
  )
}

// ---------- Page ----------

function SettingsSkeleton() {
  return (
    <div role="status" aria-label="Loading server settings" className="space-y-4">
      <Skeleton className="h-7 w-48" />
      {Array.from({ length: 4 }).map((_, i) => (
        <Skeleton key={i} className="h-32 w-full" />
      ))}
    </div>
  )
}

const EMPTY_SAVING: Record<SectionId, boolean> = {
  security: false,
  sensorPush: false,
  aliases: false,
  notifications: false,
  retention: false,
}
const EMPTY_SAVED: Record<SectionId, boolean> = { ...EMPTY_SAVING }
const EMPTY_ERRORS: Record<SectionId, SectionError | null> = {
  security: null,
  sensorPush: null,
  aliases: null,
  notifications: null,
  retention: null,
}

export function ServerSettingsPage() {
  const { data, history, loading, refused, error, refreshFailed, historyError, refetch } =
    useServerSettings()
  const [saving, setSaving] = useState(EMPTY_SAVING)
  const [saved, setSaved] = useState(EMPTY_SAVED)
  const [errors, setErrors] = useState(EMPTY_ERRORS)
  const [focusId, setFocusId] = useState<string | null>(null)
  const [clearTarget, setClearTarget] = useState<{ key: string; label: string } | null>(null)
  const [clearError, setClearError] = useState<string | null>(null)
  const [clearBusy, setClearBusy] = useState(false)
  // UI-2: after a successful clear the trigger unmounts; park focus on the section heading.
  const clearedFocusRef = useRef<string | null>(null)

  useEffect(() => {
    if (focusId) {
      document.getElementById(focusId)?.focus()
      setFocusId(null)
    }
  }, [focusId, errors])

  async function save(section: SectionId, changes: Record<string, unknown>) {
    if (Object.keys(changes).length === 0) return
    setSaving((s) => ({ ...s, [section]: true }))
    setSaved((s) => ({ ...s, [section]: false }))
    setErrors((s) => ({ ...s, [section]: null }))
    try {
      const resp = await fetchApi("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ changes }),
      })
      if (resp.ok) {
        setSaved((s) => ({ ...s, [section]: true }))
        refetch()
        return
      }
      const detail = await readDetail(resp)
      const fields: Record<string, string> = {}
      if (resp.status === 422) {
        for (const key of SECTION_KEYS[section]) {
          if (FIELD_IDS[key] && detail.startsWith(`${key}:`)) {
            fields[key] = detail.slice(key.length + 1).trim()
            break
          }
        }
      }
      if (resp.status === 422 && section === "aliases") {
        // UI-5: map a 422 that names an alias entry to that row.
        const sent = Object.keys((changes[K.aliases] as Record<string, string> | undefined) ?? {})
        const quoted = [...detail.matchAll(/'([^']+)'/g)].map((m) => m[1])
        const host = quoted.find((q) => sent.includes(q))
        if (host) {
          fields[`${ALIAS_ROW_PREFIX}${host}`] = detail.replace(/^remediation_aliases:\s*/, "")
        }
      }
      const fieldKey = Object.keys(fields)[0]
      if (fieldKey?.startsWith(ALIAS_ROW_PREFIX)) {
        setErrors((s) => ({ ...s, [section]: { banner: null, fields } }))
        setFocusId(aliasOldId(fieldKey.slice(ALIAS_ROW_PREFIX.length)))
      } else if (fieldKey) {
        setErrors((s) => ({ ...s, [section]: { banner: null, fields } }))
        setFocusId(FIELD_IDS[fieldKey] ?? null)
      } else {
        const text = detail.replace(/\.$/, "")
        setErrors((s) => ({
          ...s,
          [section]: {
            banner: `${SECTION_TITLES[section]} was not saved: ${text}. Fix the value and save again.`,
            fields: {},
          },
        }))
        setFocusId(`${section}-banner`)
      }
    } catch {
      setErrors((s) => ({
        ...s,
        [section]: {
          banner: `${SECTION_TITLES[section]} was not saved. Could not reach the server. Try again.`,
          fields: {},
        },
      }))
      setFocusId(`${section}-banner`)
    } finally {
      setSaving((s) => ({ ...s, [section]: false }))
    }
  }

  async function confirmClear() {
    if (!clearTarget) return
    setClearBusy(true)
    setClearError(null)
    try {
      const resp = await fetchApi(`/api/settings/${clearTarget.key}`, { method: "DELETE" })
      if (!resp.ok) {
        setClearError(`The override was not cleared: ${await readDetail(resp)}`)
        return
      }
      const sec = sectionOfKey(clearTarget.key)
      clearedFocusRef.current = sec ? sectionHeadingId(sec) : null
      setClearTarget(null)
      refetch()
    } catch {
      setClearError("The override was not cleared: the server could not be reached.")
    } finally {
      setClearBusy(false)
    }
  }

  const byKey: Record<string, ServerSettingEntry> = {}
  for (const s of data?.settings ?? []) byKey[s.key] = s
  const ctx: SectionCtx = {
    byKey,
    saving,
    saved,
    errors,
    save,
    requestClear: (key, label) => {
      setClearError(null)
      setClearTarget({ key, label })
    },
  }

  return (
    <div className="space-y-4 max-w-3xl">
      <div>
        <h1 className="text-xl font-semibold text-foreground">Server Settings</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Settings that apply to every scan this server runs. Values set by an environment variable cannot be changed here.
        </p>
      </div>

      {loading ? (
        <SettingsSkeleton />
      ) : refused ? (
        <Card role="status" className="p-4">
          <h2 className="text-base font-semibold">Server settings are turned off</h2>
          <p className="text-sm text-muted-foreground mt-1">
            This page needs an API token. Set <code className="font-mono">QUIRK_API_TOKEN</code> on the server, restart the dashboard, then sign in.
          </p>
        </Card>
      ) : error || !data ? (
        <EmptyStateCard
          message={
            error?.status
              ? `Server settings could not be loaded (HTTP ${error.status}). Check that the dashboard API is reachable, then reload the page.`
              : "Server settings could not be loaded. Check that the dashboard API is reachable, then reload the page."
          }
        />
      ) : (
        <>
          {refreshFailed && (
            <div role="status" className="rounded-md border border-border px-4 py-3 text-sm text-foreground">
              The page could not refresh. Values shown may be out of date; your unsaved edits are kept. Reload to see current values.
            </div>
          )}
          <SecuritySection ctx={ctx} />
          <SensorPushSection ctx={ctx} />
          <AliasSection ctx={ctx} />
          <NotificationsSection ctx={ctx} />
          <RetentionSection ctx={ctx} />
          <HistorySection entries={history} loadFailed={historyError} />
          <YamlOnlySection items={data.yaml_only} />
        </>
      )}

      <Dialog
        open={clearTarget !== null}
        onOpenChange={(open) => !open && !clearBusy && setClearTarget(null)}
      >
        <DialogContent
          onCloseAutoFocus={(ev) => {
            const id = clearedFocusRef.current
            if (id) {
              ev.preventDefault()
              clearedFocusRef.current = null
              document.getElementById(id)?.focus()
            }
          }}
        >
          <DialogHeader>
            <DialogTitle>Clear this override?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            {clearTarget
              ? `${clearTarget.key} goes back to its config.yaml value, or to the default (${DEFAULT_TEXT[clearTarget.key] ?? "unset"}) if config.yaml sets none. The change is recorded in the history.`
              : ""}
          </p>
          {clearError && <p className="text-sm text-destructive">{clearError}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setClearTarget(null)} disabled={clearBusy}>
              Keep Override
            </Button>
            <Button variant="destructive" onClick={() => void confirmClear()} disabled={clearBusy}>
              Clear Override
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
