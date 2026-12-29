export interface SubScores {
  // Phase 188 SCORE-06 (RQ-3 schema-compatibility check): null when
  // compute_readiness_score() excluded that category as unassessed
  // (exclude-and-rescale) rather than a fabricated 0-25 value.
  hygiene: number | null
  modern_tls: number | null
  identity_trust: number | null
  agility_signals: number | null
  data_at_rest: number | null
  data_in_motion: number | null
}

export interface ScoreData {
  // Phase 188 SCORE-06 (RQ-3 schema-compatibility check): null means "not
  // computed" -- zero domains were assessed, never a fabricated 0/100.
  score: number | null
  // Phase 194 / VERDICT-01 / D-20: null means "never computed" (the
  // score_raw dict genuinely lacked a rating key), distinguishable from a
  // computed "POOR".
  rating: string | null
  // SCORE-04 / D-09/D-10 (184.4): optional to mirror the Pydantic Optional[str] = None
  // field. Absent/undefined means the band was NOT capped.
  rating_cap_reason?: string
  subscores: SubScores
  drivers: Record<string, unknown>[]
  // Phase 188 SCORE-06 — coverage/version disclosure, additive keys mirroring
  // quirk/dashboard/api/schemas.py's ScoreData. Optional so a pre-188-shaped
  // payload (absent fields) remains a valid ScoreData.
  domains_assessed?: number
  domains_total?: number
  score_divisor?: number
  coverage_disclosure?: string
  scoring_version?: string
  scoring_version_note?: string
  // Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
  // Phase 278 D-16 (SCORE-31): set only when the server failed to compute the
  // score; the API's fixed text, rendered verbatim. Absent/null otherwise.
  not_computed_reason?: string | null
}

export interface ConfidenceData {
  // Phase 278 D-32: null when confidence could not be computed (never 0).
  confidence_score: number | null
  confidence_rating: string
  // 184.1-06 / SC-3 / D-12: optional to mirror the Pydantic Optional[str] = None field.
  confidence_formula_version?: string
  factor_breakdown: Record<string, unknown>
}

export interface FindingItem {
  // Phase 272 D-04: `id` is a per-row handle (CryptoEndpoint.id, shared by every
  // finding derived from the same endpoint, null for derived findings with no
  // endpoint row). It is NOT the storyline fetch key. `finding_key` is: a
  // 64-hex key unique within one derived list (D-01/D-02), never null on any
  // response, and every finding opens its Storyline by it.
  id: number | null
  finding_key: string
  host: string
  port: number
  severity: string
  title: string
  protocol?: string
  description?: string
  remediation?: string
  quantum_risk?: string
  // Phase 279 D-08/D-18: set by the server where the text is set; the page never compares the text.
  quantum_risk_class?: string | null
  source?: string
  sensor_id?: string | null
  segment?: string | null
}

// Phase 202-02 / STORY-01, STORY-02 / D-01, D-06, D-07 — 202-UI-SPEC.md's
// "Type Contract", locked verbatim (field names, order, and shape are NOT
// Claude's discretion; only the discretion grant in D-01 applies to naming
// choices made BEFORE this spec existed). Every field is
// required-and-nullable (`T | null`), never optional (`?:`), per 201-UI-E2:
// `?:` admits `undefined` alongside `null` and the type system stops
// enforcing honest absence. The Pydantic mirror (202-03) must always
// serialise every field explicitly (never `exclude_none`) so this TS type
// stays honest — a field the backend "forgot" to compute must arrive as an
// explicit `null`, never simply missing from the JSON body.
export interface FindingStoryline {
  finding_id: number | null
  finding_key: string
  narrative: string | null
  quantum_impact: string | null
  remediation_guidance: string | null
  theme_slug: string | null
  theme_title: string | null
  theme_score_lift: number | null
  theme_finding_count: number | null
  theme_closed_count: number | null
  // Phase 269 D-08: why theme_slug is null. REQUIRED (not `?:`): the server
  // always serialises it and defaults it to "undeterminable".
  theme_status: "themed" | "no_theme" | "undeterminable"
  finding_position: number | null
}

export interface CertItem {
  host: string
  port: number
  cert_subject?: string
  cert_issuer?: string
  cert_not_after?: string
  cert_pubkey_alg?: string
  cert_pubkey_size?: number
  quantum_safety?: string
}

export interface CbomComponent {
  algorithm: string
  type?: string
  key_size?: number
  quantum_safety?: string
  source_systems: string[]
  sensor_id?: string | null
  segment?: string | null
}

export interface HardwareComponent {
  host: string
  port: number
  vendor: string
  model: string
  pqc_status: string
  remediation_tier: string
  // Phase 140 BRIDGE-03 — matches quirk/dashboard/api/schemas.py
  // HardwareComponent.bridge_status wire name.
  bridge_status?: string | null
}

export interface RoadmapNode {
  id: string
  title: string
  timeframe: string
  why?: string
  phase: string
  // Phase 181 SURF-03 — persisted closure state, joined by slug (never by
  // the display `id` above, which has no stable identity across responses).
  closure_state?: string | null
  slug?: string | null
  // Phase 201 LIFT-05 — advisory point delta if this item is resolved,
  // joined by `slug` above. null is honest absence; never render as 0.
  // Required `number | null` (never `undefined`) per 201-UI-SPEC.md line
  // 112 — matches the Phase 199 `Optional[float]` widening convention.
  score_lift: number | null
}

export interface RoadmapEdge {
  source: string
  target: string
  reason?: string
}

export interface RoadmapData {
  nodes: RoadmapNode[]
  edges: RoadmapEdge[]
  // Phase 278 D-32: set only when evidence building failed, so "no roadmap was
  // computed" reads differently from "nothing to do". Null/absent otherwise.
  not_computed_reason?: string | null
}

// ---- Closure Burndown (Phase 181 SURF-03) ----
// Mirrors quirk/dashboard/api/schemas.py BurndownBucket/ClosureBurndown
// field for field. Deliberately NO total/percent/severity/host/port field.

export interface BurndownBucket {
  bucket: string // "key_establishment" | "digital_signature" | "unmapped"
  date?: string | null
  standard?: string | null
  fingerprints: number
  open: number
  closed: number
  not_observed: number
  resurfaced: number
  open_like: number
}

export interface ClosureBurndown {
  buckets: BurndownBucket[]
  unavailable_reason?: string | null
  // Phase 258 CAL-05 D-10: the persisted scan-level closure refusal key. Set
  // means unavailable_reason is the refusal sentence and no table renders.
  refusal_reason_key?: string | null
}

export interface ScanMeta {
  scan_id: string
  // Phase 268 D-02: the run key the response was resolved from (round-trips
  // as ?scan_id=; meta.scan_id does not). When scan_id was omitted it is null
  // only for a NULL-key session; when scan_id was given it always echoes the
  // requested id, which may itself name a NULL-key session. Absent on older servers.
  scan_run_id?: string | null
  scanned_at?: string
  total_endpoints: number
  total_findings: number
}

export interface IdentityFinding {
  host: string
  port: number
  severity: string
  title: string
  protocol?: string
  description?: string
  remediation?: string
  quantum_risk?: string
  quantum_risk_class?: string | null
  source?: string
  algorithm: string
  category?: string
  instance?: string
}

export interface MotionFinding {
  host: string
  port: number
  severity: string
  title: string
  protocol?: string
  description?: string
  remediation?: string
  quantum_risk?: string
  source?: string
  tls_version?: string
  cipher_suite?: string
  cert_not_after?: string
  plaintext_exposed: boolean
  starttls_warning: boolean
}

// Phase 67 RESUME-02
export interface PartialFailureEntry {
  stage: string
  scanner: string
  error_category: string
  error_message: string
  endpoint_count: number
}

// Phase 128 HWCOMPAT-07
export interface HardwareFinding {
  host: string
  port: number
  severity: string       // "HIGH" | "MEDIUM" | "LOW" | "INFO" — derived from tier
  title: string
  description?: string
  remediation?: string
  quantum_risk?: string
  // Hardware-specific
  vendor: string
  model?: string | null
  pqc_status: string     // "supported" | "partial" | "unsupported" | "VENDOR-SILENT"
  remediation_tier: string  // "Tier 1" | "Tier 2" | "Tier 3" | "Tier N/A"
  confidence: string     // "high" | "medium" | "low" | "unknown"
  fingerprint_method: string  // "ssh_banner" | "http_mgmt" | "unknown"
  eol_date?: string | null
  // Phase 139 SNMPV3-02 — carries the full negotiated-state label (e.g.
  // "v3 auth+priv" | "v3 authNoPriv" | "v3 noAuthNoPriv" | "v2c" | "v3-failed-fell-back" | "none");
  // matches quirk/dashboard/api/schemas.py HardwareComponent.snmp_version wire name.
  // No separate snmp_security_level field exists on the wire schema — snmp_version
  // alone carries the state the badge renders.
  snmp_version?: string | null
  // Phase 140 BRIDGE-03 — matches quirk/dashboard/api/schemas.py
  // HardwareFinding.bridge_status wire name. "partial_only" | "upstream_mitigated" | null.
  bridge_status?: string | null
  // Phase 141 OTICS-05 — Modbus/TCP + BACnet/IP fingerprint fields; matches
  // quirk/dashboard/api/schemas.py HardwareFinding modbus_*/bacnet_* wire names.
  // probe_state: "identified" | "no_response" | "no_match" | "aborted_anomalous_response"
  //   | "aborted_error_response" (Phase 253 D-03) | null.
  modbus_vendor?: string | null
  modbus_model?: string | null
  modbus_firmware?: string | null
  modbus_probe_state?: string | null
  bacnet_vendor?: string | null
  bacnet_model?: string | null
  bacnet_firmware?: string | null
  bacnet_probe_state?: string | null
  // Phase 142 CVE-01 — curated CVE correlation; matches
  // quirk/dashboard/api/schemas.py HardwareFinding cve_* wire names.
  cve_matches?: { cve_id: string; severity: string; source_url: string }[] | null
  cve_confidence?: string | null
  cve_attempted?: boolean | null
  // 259 review WR-05 — HardwareFinding.cve_not_compared: version-ranged entries
  // the device's version could not be compared with; > 0 with no match renders
  // CVE_NOT_COMPARED_TEXT, never CVE_NO_MATCH_TEXT.
  cve_not_compared?: number | null
  // Phase 253 D-06 / A-07 — matches quirk/dashboard/api/schemas.py
  // HardwareFinding.is_partial_scan wire name. True when the device row came from
  // a --check-in partial re-probe (rendered as a "Check-in" badge); NULL device
  // rows are projected as false by the API.
  is_partial_scan?: boolean
}

// Phase 262 D-04 / D-07 — GET /api/hardware/fleet. Each item is the existing
// HardwareFinding wire shape plus provenance fields (last_seen_kind is derived
// server-side; "unrecorded" is a legacy row with no scan or sensor key).
export type LastSeenKind = "scan" | "check_in" | "sensor_push" | "unrecorded"

export interface FleetHardwareFinding extends HardwareFinding {
  last_seen_kind: LastSeenKind
  scan_run_id: string | null
  push_payload_id: string | null
  scanned_at: string | null
}

export interface FleetHardwareResponse {
  devices: FleetHardwareFinding[]
}

// Phase 39 GAP-04
export interface DarFinding {
  host: string
  port: number
  severity: string
  title: string
  protocol?: string
  description?: string
  remediation?: string
  quantum_risk?: string
  source?: string
  category: string            // "database" | "object_storage" | "kubernetes" | "vault"
  // Phase 235.3 COVTRUTH-04: per-row scan error text recorded by the scanner (plan 02)
  scan_error?: string | null
  // Database
  encryption_at_rest?: boolean | null
  tls_in_transit?: boolean | null
  // Object Storage
  encryption_mode?: string | null
  kms_key_id?: string | null
  public_access?: boolean | null
  versioning?: boolean | null
  // Kubernetes
  namespace?: string | null
  secret_type?: string | null
  encryption_provider?: string | null
  // Vault
  seal_type?: string | null
  auto_unseal?: boolean | null
  mount_type?: string | null
}

export interface ScanSession {
  scan_id: string
  scanned_at: string
  total_endpoints: number
  // 188 review CR-04: null means the scan's score was not computed (zero
  // domains assessed) — never a fabricated 0. Mirrors CompareScanSummary.
  score: number | null
  profile: string | null
  calibration: string | null
  target: string | null
  finding_counts: { high: number; medium: number; low: number }
  // SCORE-04 / D-07 (184.4): session-history rating + optional cap reason;
  // "" is not a real band (pre-fix rows). Added per 199 review IN-01.
  rating: string
  rating_cap_reason?: string | null
  // Phase 237 D-09: absent (older server) is treated as "complete".
  status?: "complete" | "running" | "incomplete"
  // 264 D-06: scoring raised for this session (distinct from status and
  // from a null score, which means not assessed).
  score_error?: boolean
  // Phase 250 D-09: the owning job id; absent for CLI-run scans (no config to clone).
  job_id?: string | null
  // Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
}

export interface CompareScanSummary {
  scan_id: string
  scanned_at: string
  // Phase 188 SCORE-06 / 199 review WR-02: null means the scan's score was
  // not computed (zero domains assessed) — never a fabricated 0.
  score: number | null
  subscores: SubScores
  // SCORE-04 / D-07 (184.4): per-side rating + optional cap reason.
  rating: string
  rating_cap_reason?: string | null
  // Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
  // Phase 268 D-08: per-side completion status. Phase 237 D-09: absent (older
  // server) is treated as "complete". The server keeps sending numbers; the
  // client withholds them for a non-complete side.
  status?: "complete" | "running" | "incomplete"
}

// Phase 188 SCORE-06 / 199 review WR-02: null means the delta could not be
// computed because the category was unassessed on at least one side —
// never a fabricated 0 delta.
export interface SubscoreDelta {
  hygiene: number | null
  modern_tls: number | null
  identity_trust: number | null
  agility_signals: number | null
  data_at_rest: number | null
  data_in_motion: number | null
}

export interface CompareFinding {
  host: string
  protocol?: string
  severity: string
  description?: string
  // Phase 237 D-04: additive identity fields; absent on older servers.
  port?: number | null
  title?: string | null
  // Phase 268 D-12: finding instance (cert serial / JWKS kid / template CN).
  instance?: string | null
}

export interface CompareEndpoint {
  host: string
  reason?: string
}

// Phase 156 HWLC-10 — hardware lifecycle drift event, mirrors
// quirk/dashboard/api/schemas.py HardwareDriftEventItem. Deliberately carries
// no `severity` field (D-06) — lifecycle drift is advisory-only and must
// never be rendered as a ranked/scored signal.
export interface HardwareDriftEventItem {
  host: string
  port: number
  event_type: "tier_crossing" | "upstream_mitigated_change" | "cve_delta" | "eol_state_change"
  old_value: string | null
  new_value: string | null
  direction: "improved" | "worsened" | "neutral"
  detected_at: string
  vendor: string | null
  model: string | null
  is_partial_scan: boolean
}

// Phase 156 HWLC-10 — mirrors quirk/dashboard/api/schemas.py HardwareDriftResponse.
export interface HardwareDriftResponse {
  has_prior_scan: boolean
  latest_scan_at: string | null
  latest_events: HardwareDriftEventItem[]
  historical_events: HardwareDriftEventItem[]
  historical_truncated: boolean
}

// Phase 161 HWLC-19 — catalog-level vendor PQC trend event, mirrors
// quirk/dashboard/api/schemas.py VendorPqcTrendEventItem (Phase 160
// HWLC-17). Deliberately carries NO host/port/direction/is_partial_scan/
// severity field — this is a vendor-scoped, advisory-only projection, not
// a device-scoped drift event like HardwareDriftEventItem.
export interface VendorPqcTrendEventItem {
  vendor: string
  event_type: string
  old_value: string | null
  new_value: string | null
  detected_at: string
  confirmed_at: string | null
}

// Phase 161 HWLC-19 — mirrors quirk/dashboard/api/schemas.py
// VendorPqcTrendResponse. Only `events`/`truncated` — no has_prior_scan or
// historical_events fields like HardwareDriftResponse.
export interface VendorPqcTrendResponse {
  events: VendorPqcTrendEventItem[]
  truncated: boolean
}

export interface CompareResponse {
  scan_a: CompareScanSummary
  scan_b: CompareScanSummary
  // Phase 188 SCORE-06 / 199 review WR-02: null means one or both sides had
  // no computed score — never a fabricated 0 delta.
  score_delta: number | null
  subscore_deltas: SubscoreDelta
  added_findings: CompareFinding[]
  removed_findings: CompareFinding[]
  endpoints_only_in_a: string[]
  endpoints_only_in_b: string[]
  changed_endpoints: CompareEndpoint[]
  // Phase 156 HWLC-10
  hardware_drift: HardwareDriftEventItem[]
}

// Phase 235.3 COVTRUTH-04: per-phase coverage record (GET /api/scans/{id}/coverage)
export interface ScanCoveragePhase {
  phase_name: string
  label: string
  status: string
  reason: string | null
  detail: string | null
  duration_sec: number | null
}

export interface ScanCoverageResponse {
  recorded: boolean
  ran: number
  skipped: number
  phases: ScanCoveragePhase[]
}

/** Phase 279 D-17: a protocol card's count of checks that did not finish. */
export interface IdentityCheckState {
  protocol: string
  incomplete_count: number
}

export interface ScanLatestResponse {
  meta: ScanMeta
  score: ScoreData
  confidence: ConfidenceData
  findings: FindingItem[]
  certificates: CertItem[]
  cbom_components: CbomComponent[]
  roadmap: RoadmapData
  identity_findings: IdentityFinding[]
  // Phase 279 D-17: per identity protocol, how many checks did not finish (counts only, protocols
  // with none left out). Optional: an older payload omits it and the page reads it as [].
  identity_checks?: IdentityCheckState[]
  motion_findings: MotionFinding[]
  dar_findings: DarFinding[]
  hardware_findings: HardwareFinding[]  // Phase 128 HWCOMPAT-07
  hardware_devices: HardwareComponent[]  // Phase 134 CBOM-02
  partial_failures?: PartialFailureEntry[]  // Phase 67 RESUME-02
  coverage?: ScanCoverageResponse | null  // Phase 235.3 COVTRUTH-04
  burndown?: ClosureBurndown | null  // Phase 181 SURF-03
  // Phase 194 / DASH-09 / D-13: count of TLS endpoints excluded from
  // `certificates` (phantom rows). Non-optional -- the Pydantic default
  // (int = 0) guarantees the key is always present in the JSON.
  excluded_cert_count: number
  // Phase 201 LIFT-05 — advisory simulation of the score if every modelable
  // roadmap item were resolved. Top-level sibling of `roadmap`, never a
  // field of `score`. null when unassessed or the projection failed.
  // Required `number | null` (never `undefined`) per 201-UI-SPEC.md line
  // 112 — matches the Phase 199 `Optional[float]` widening convention.
  projected_score: number | null
  // Phase 259 D-09 — scan-level curated CVE snapshot staleness; matches
  // quirk/dashboard/api/schemas.py ScanLatestResponse.cve_snapshot_stale /
  // cve_last_verified. Optional here because older fixtures omit them; the
  // API always sends both (defaults false / null).
  cve_snapshot_stale?: boolean
  cve_last_verified?: string | null
}

export interface SampleFinding {
  host: string
  port: number
  protocol: string
  severity: string
}

export interface TrendReport {
  current_session_ts: string | null
  previous_session_ts: string | null
  current_score: number | null
  previous_score: number | null
  score_delta: number | null
  new_high: number
  new_medium: number
  new_low: number
  resolved_high: number
  resolved_medium: number
  resolved_low: number
  scan_errors_new_count: number
  scan_errors_resolved_count: number
  new_findings_sample: SampleFinding[]
  resolved_findings_sample: SampleFinding[]
  severity_transitions: SeverityTransition[]
  new_total: number
  resolved_total: number
  // Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
  // 258 review WR-05: the previous session's calibration, and when the two
  // differ the API's calibration_change_note, rendered verbatim beside the delta.
  previous_calibration_profile?: string | null
  previous_calibration_recorded?: boolean | null
  calibration_changed?: boolean
  calibration_change_note?: string | null
}

// Mirrors SeverityTransitionResponse — an endpoint whose severity changed
// between two sessions without its identity changing (199 review WR-03).
export interface SeverityTransition {
  host: string
  port: number
  protocol: string
  previous_severity: string | null
  current_severity: string | null
}

// Phase 64 TREND-01: timeline types
export interface TrendFindingCounts {
  high: number
  medium: number
  low: number
}

export interface TrendSessionPoint {
  session_ts: string       // ISO 8601 string
  // Phase 199 TRIAGE-10: null means the session's score was not computed
  // (zero domains assessed) — never a fabricated 0. Mirrors ScanSession.score.
  score: number | null
  subscores: SubScores     // reuses existing SubScores interface
  finding_counts: TrendFindingCounts
  // Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
}

export interface TrendTimeline {
  sessions: TrendSessionPoint[]
  // 264 D-08: sessions whose scoring failed; they are not plotted.
  unscored_sessions?: number
}

// ============== QRAMM (Phase 54) ==============

export interface QuestionItem {
  question_number: number
  dimension: string
  practice_area: string
  text: string
  maturity_labels: string[]
}

export type MaturityValue = 1 | 2 | 3 | 4

export interface QRAMMSessionSummary {
  session_id: number
  org_name: string | null
  created_at: string | null
  status: string | null
  answers_count: number
}

export interface QRAMMAnswerRead {
  question_number: number
  answer_value: number | null
  suggested_answer: number | null
  confirmed_at: string | null
  evidence_note: string | null
}

export interface QRAMMProfileResponse {
  profile_id: number
  session_id: number
  multiplier: number
}

export interface QRAMMScoreResponse {
  // Phase 234 D-14: mean over assessed dimensions only; null when none is assessed (Indeterminate).
  overall: number | null
  maturity: string
  dimensions: Record<string, { score: number; weighted: number }>
  profile_multiplier: number
  // Phase 234 D-15/D-23: optional because a score saved before Phase 234 lacks them (D-25 legacy).
  answered_by_dimension?: Record<string, number>
  // Phase 257 D-26 (SCORE-21): the answer values the score was computed from,
  // {dimension: {str(question_number): answer_value}}; absent on a score saved before Phase 257.
  answers_by_dimension?: Record<string, Record<string, number>>
  assessed_dimensions?: string[]
  dimensions_assessed?: number
  dimensions_total?: number
}

// Phase 231 D-02: mirrors quirk.qramm.compliance_map.RowCoverageStatus
// Phase 234 D-15: "stale" = answers changed after the saved score (relevance_score null).
export type QRAMMRowCoverageStatus = "covered" | "partial" | "self-assessed" | "pending" | "n/a" | "stale"

// Phase 55 QRAMM-15: Compliance Map row returned by
// GET /api/qramm/sessions/{id}/compliance-map
// Phase 231: coverage_status carries the per-session assessment state; scanner_informed stays scanner-only (D-04).
export interface QRAMMComplianceMapRow {
  practice_number: string
  practice_area: string
  dimension: string
  framework: string
  static_weight: number
  relevance_score: number | null
  scanner_informed: boolean
  coverage_status: QRAMMRowCoverageStatus | null
}

// Phase 231 D-20: GET /api/qramm/sessions/{id} (routes/qramm.py SessionRead). `score` is the
// persisted score_json dict, or null when the session has never been scored. Only the fields
// the print hook reads are declared.
export interface QRAMMSessionDetail {
  session_id: number
  status: string | null
  score: QRAMMScoreResponse | null
  // Phase 234 D-15/D-25: live answers differ from the saved counts, or the score is legacy.
  score_stale?: boolean
  // Phase 234 D-25/D-27: "current" | "recalculate" (legacy score) | "stale" (answers changed after
  // the score), null when unscored. Print consumes it (234 review IN-03).
  score_overall_state?: "current" | "recalculate" | "stale" | null
}

// Phase 193 Plan 07 (PARITY-02): mirrors
// quirk/dashboard/api/schemas.py ConnectorAvailabilityEntry/Response.
export interface ConnectorAvailabilityEntry {
  flag: string
  label: string
  category: string
  available: boolean
  reason: string
  install_hint: string
}

export interface ConnectorAvailabilityResponse {
  connectors: ConnectorAvailabilityEntry[]
  unavailable_count: number
}

// Phase 194 Plan 05 (PARITY-04, D-01..D-04): mirrors
// quirk/dashboard/api/schemas.py AdvancedScanFields — all optional
// (delta-only, only operator-touched keys are ever present).
// D-19: tls_enum_mode excludes "off" (scanner silently coerces it to
// "fast"); D-21: data_classification excludes "restricted" (not a real
// value anywhere in the codebase); D-18: no ports_ssh field — out of scope
// (see backlog 999.106).
// Phase 198 Plan 02 (PARITY-08/PARITY-09, D-01..D-04/D-09/D-11): extended
// from 8 to 27 fields — 11 new per-scanner timeouts, 2 retry backoff
// fields, 5 concurrency knobs (D-02: five, not the four REQUIREMENTS.md
// predicted), and tls_designated_ports. Must stay name-for-name identical
// to the Pydantic model — see the lockstep check in 198-02-PLAN.md Task 1.
export interface AdvancedScanFields {
  ports_tls?: string
  tls_enum_mode?: "fast" | "deep"
  include_sni?: boolean
  timeout_default_seconds?: number
  timeout_tls_seconds?: number
  timeout_ssh_seconds?: number
  data_classification?: "public" | "internal" | "confidential" | "regulated"

  // Phase 198 / D-01 / D-11: 11 new per-scanner timeouts, 1-600s.
  timeout_fingerprint_seconds?: number
  timeout_jwt_seconds?: number
  timeout_container_seconds?: number
  timeout_source_seconds?: number
  timeout_dnssec_seconds?: number
  timeout_saml_seconds?: number
  timeout_kerberos_seconds?: number
  timeout_vault_seconds?: number
  timeout_db_connect_seconds?: number
  timeout_broker_seconds?: number
  timeout_email_seconds?: number

  // Retry fields (retry_count, retry_backoff_*) were retired in Phase 249 D-03:
  // the server still accepts and ignores them for old saved jobs.

  // Phase 198 / D-02 / D-11: 5 live-enumerated concurrency knobs, 1-500.
  scan_concurrency?: number
  fingerprint_concurrency?: number
  tls_concurrency?: number
  ssh_concurrency?: number
  motion_concurrency?: number

  // Phase 198 / D-03: port-spec string, parsed by parse_port_spec —
  // identical treatment to ports_tls above.
  tls_designated_ports?: string
}

// Phase 197 Plan 02 (PARITY-05/PARITY-06, D-09): a `gke_clusters`/
// `aks_clusters` element — mirrors quirk/dashboard/api/schemas.py's
// `_K8S_CLUSTER_DICT_KEYS` element-shape map. `location` is GKE-only,
// `resource_group` is AKS-only; never both on the same element.
export interface ConnectorClusterRef {
  name: string
  location?: string
  resource_group?: string
}

// Phase 197 Plan 02 (PARITY-05/PARITY-06): widens the connectors overlay
// value union from `enable_*`-boolean-only to the 37-field mixed type that
// quirk/dashboard/api/schemas.py::_CONNECTOR_DETAIL_KEY_TYPES /
// validate_connectors_overlay (Phase 197 Plan 01) now accepts.
export type ConnectorOverlayValue = boolean | string | number | string[] | ConnectorClusterRef[]

// Phase 65 UI-SCAN-01/02: dashboard-initiated scan job types
// Phase 121 PORT-07/08: port_scope + custom_ports added
// Phase 193 Plan 07 (PARITY-02/PARITY-03, D-11/D-13): connectors/credentials
// are deliberately separate optional fields, mirroring
// quirk/dashboard/api/schemas.py ScanSubmitRequest.
// Phase 194 Plan 05 (PARITY-04, D-01/D-02): advanced is the delta-only
// AdvancedScanFields overlay, omitted from the request body entirely when
// empty.
// Phase 197 Plan 02 (PARITY-05/PARITY-06): `connectors` widened to
// `ConnectorOverlayValue` to carry the 37 detail fields alongside the
// pre-existing `enable_*` boolean toggles.
export interface ScanSubmitRequest {
  targets: string
  profile: "quick" | "standard" | "deep"
  calibration: "strict" | "balanced" | "lenient"
  enable_nmap: boolean
  port_scope: "common" | "top1000" | "all" | "custom"
  custom_ports?: string
  connectors?: Record<string, ConnectorOverlayValue>
  credentials?: Record<string, string>
  advanced?: AdvancedScanFields
  // Phase 250 / PARITY-10 (D-01, D-02, A-03): delta-only per-scan fields.
  include_ips?: string[]
  exclude_ips?: string[]
  assessment?: AssessmentRequestFields
  // Phase 250 / PARITY-10 (D-04, A-07): mutually exclusive; base64 JSON upload.
  openapi_spec_url?: string
  openapi_spec_upload?: { filename: string; content_b64: string }
}

// Phase 250 / PARITY-10: the "Report details" overlay (mirrors
// quirk/dashboard/api/schemas.py AssessmentFields). data_classification stays
// on AdvancedScanFields.
export interface AssessmentRequestFields {
  name?: string
  report_owner?: string
  timezone?: string
  crown_jewels?: string[]
}

// Phase 193 Plan 07 (PARITY-03, D-15): non-blocking response addition when
// a connector was enabled with blank credentials.
export interface CredentialWarning {
  connector: string
  message: string
}

export interface JobStatus {
  job_id: string
  status: "queued" | "running" | "completed" | "failed" | "cancelled"
  current_stage: string | null
  started_at: string | null
  completed_at: string | null
  scan_run_id: string | null
  error_message: string | null
  stage_index: number
  stage_total: number
  discovery_batch_index: number | null
  discovery_batch_total: number | null
  discovery_hosts_checked: number | null
}

// Phase 111 — Distributed On-Prem Scanner types

export interface SensorRegistryItem {
  sensor_id: string
  segment: string
  sensor_version?: string | null
  last_push_at?: string | null  // ISO datetime string
  status: "current" | "stale" | "unknown"
  // True until the sensor has sent a verified push. Absent is read as true.
  legacy_input_accepted?: boolean
}

export interface SensorRegistryResponse {
  sensors: SensorRegistryItem[]
}

// Phase 258 CAL-03 D-06: one coverage-skip ADVISORY row pushed by a sensor.
export interface MergeCoverageSkip {
  sensor_id?: string | null
  segment?: string | null
  host?: string | null
  category: string
}

export interface MergeLatestData {
  scan_id?: string | null
  merged_at?: string | null   // ISO datetime string
  score?: number | null
  endpoint_count: number
  sensor_count: number
  coverage_warning?: Record<string, unknown> | null
  // Phase 199 TRIAGE-10: an unassessed segment carries null, never a
  // fabricated 0 — mirrors MergeLatestData.score above.
  per_segment_scores: Record<string, number | null>
  // Phase 258 CAL-01 D-04 / A-03 (merged view): the calibration this score was computed
  // under. calibration_recorded false means it did not come from the scan's
  // stored row; calibration_note then carries the API's sentence, rendered
  // verbatim (no page computes or hard-codes it). Optional for older servers.
  calibration_profile?: string | null
  calibration_recorded?: boolean | null
  calibration_note?: string | null
  // Phase 258 CAL-03 D-06 / A-04: pushed coverage-skip rows, and the sensors
  // whose latest push predates skip reporting ("not reported", never "no skips").
  coverage_skips?: MergeCoverageSkip[]
  sensors_without_skip_reporting?: string[]
}

export interface MergeLatestResponse {
  merge: MergeLatestData | null
}

// Phase 195 (MAP-02) — Quantum Exposure Map types.
// Mirrors quirk/dashboard/api/schemas.py ExposureNode/ExposureEdge/ExposureMapResponse.
// Tier A only (195-SPIKE-DECISION.md: DECISION DEFERRED) — edge_type is
// closed to "key_reuse" | "hardware_bridge"; no severity/score field exists
// anywhere in this shape (D-11 — the map is evidence, not a scored finding).
export interface ExposureNode {
  id: string
  label: string
  is_crown_jewel: boolean
  /** "endpoint" (a scanned host:port) | "ca" (a certificate-authority hub). */
  node_type?: "endpoint" | "ca"
}

export type ExposureEdgeType = "key_reuse" | "hardware_bridge"

export interface ExposureEdge {
  source: string
  target: string
  edge_type: ExposureEdgeType
  evidence: string
}

export interface ExposureMapResponse {
  nodes: ExposureNode[]
  edges: ExposureEdge[]
  // Set from two sources (Phase 268 D-17): (1) Phase 195 WR-02, a derivation
  // or serialization failure, so a computation error is distinguishable from
  // the honest-absence empty map; (2) Phase 237 WR-01, no completed scan yet
  // (NO_COMPLETE_SCAN_REASON). Never presented as a positive "zero verified
  // exposure" assertion.
  unavailable_reason?: string | null
}

// Phase 235.3 (D-11): POST /api/config/internal-target-check. Names the New
// Scan form's JWT / SAML connector URLs the server's internal-target policy
// will refuse, so the operator sees it before submit. Warning only; the
// policy stays server-side. Names mirror quirk/dashboard/api/schemas.py
// (InternalTargetEntry / InternalTargetCheckResponse, C-IN-03).
export interface InternalTargetEntry {
  field: string
  preview: string
  reason: string
}

export interface InternalTargetCheckResponse {
  allow_internal_targets: boolean
  config_error: string | null
  internal: InternalTargetEntry[]
  truncated: boolean
}

// Phase 250 Plan 14 (ADMIN-04): GET/PUT /api/settings, GET /api/settings/history.
// Names mirror quirk/dashboard/api/routes/settings.py.
export type ServerSettingSource = "environment" | "admin" | "config.yaml" | "default"

export interface ServerSettingEntry {
  key: string
  value: unknown
  source: ServerSettingSource
  env_var?: string | null
}

export interface ServerSettingYamlOnly {
  key: string
  reason: string
}

export interface ServerSettingsPayload {
  settings: ServerSettingEntry[]
  yaml_only: ServerSettingYamlOnly[]
}

export interface ServerSettingHistoryEntry {
  when: string
  key: string
  old_value: unknown
  new_value: unknown
  changed_by: string
  action: "set" | "clear"
}

// Phase 251 D-13: GET /api/doctor (plain-text rows, no markup).
export interface DoctorCheck {
  name: string
  status: "ok" | "warn" | "fail" | "n-a"
  detail: string
  remediation: string
  informational: boolean
}

export interface DoctorResponse {
  checks: DoctorCheck[]
  checked_at: string
}
