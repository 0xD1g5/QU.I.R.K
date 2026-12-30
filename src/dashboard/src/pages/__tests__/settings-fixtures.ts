import type { ServerSettingsPayload, ServerSettingHistoryEntry } from "@/types/api"

export const YAML_ONLY = [
  { key: "security.api_token", reason: "This page is protected by the API token, so it cannot change the token." },
  { key: "security.cors_origins", reason: "Read once at startup. A change needs a server restart." },
  { key: "scan.openapi_spec_path", reason: "The browser cannot name files on the server. Upload a spec or use a URL on New Scan." },
  { key: "assessment.logo_path", reason: "The browser cannot name files on the server." },
  { key: "notifications.email.allow_internal", reason: "Server policy: lets this channel reach loopback and private addresses, which loosens the SSRF guard. Set it in config.yaml; a channel saved on this page cannot reach internal hosts. Cloud-metadata and link-local addresses are refused when the destination is checked before sending." },
  { key: "notifications.webhook.allow_internal", reason: "Server policy: lets this channel reach loopback and private addresses, which loosens the SSRF guard. Set it in config.yaml; a channel saved on this page cannot reach internal hosts. Cloud-metadata and link-local addresses are refused when the destination is checked before sending." },
  { key: "notifications.slack.allow_internal", reason: "Server policy: lets this channel reach loopback and private addresses, which loosens the SSRF guard. Set it in config.yaml; a channel saved on this page cannot reach internal hosts. Cloud-metadata and link-local addresses are refused when the destination is checked before sending." },
]

export function payload(over: Record<string, Record<string, unknown>> = {}): ServerSettingsPayload {
  const base: Record<string, { value: unknown; source: string; env_var?: string | null }> = {
    "security.allow_internal_targets": { value: false, source: "default" },
    "security.trusted_targets": { value: ["10.0.0.0/8"], source: "admin" },
    "security.allow_cleartext_broker_probe": { value: false, source: "config.yaml" },
    "security.allow_insecure_adcs_password": { value: false, source: "default" },
    "security.allow_insecure_jwks": { value: false, source: "environment", env_var: "QUIRK_ALLOW_INSECURE_JWKS" },
    "security.require_current_sensor_push": { value: false, source: "default" },
    remediation_aliases: { value: { "old.corp.example": "new.corp.example" }, source: "admin" },
    notifications: { value: null, source: "default" },
    "scan.hardware_history_retention_days": { value: 180, source: "default" },
    "scan.hardware_drift_event_retention_days": { value: 365, source: "default" },
  }
  return {
    settings: Object.entries(base).map(([key, v]) => ({
      key,
      value: v.value,
      source: v.source,
      env_var: v.env_var ?? null,
      ...(over[key] ?? {}),
    })) as ServerSettingsPayload["settings"],
    yaml_only: YAML_ONLY,
  }
}

export function history(n = 3): ServerSettingHistoryEntry[] {
  return Array.from({ length: n }, (_, i) => ({
    when: `2026-12-0${(i % 9) + 1}T10:00:00Z`,
    key: "scan.hardware_history_retention_days",
    old_value: 180,
    new_value: 90 + i,
    changed_by: "sha256:abcdef012345",
    action: "set" as const,
  }))
}
