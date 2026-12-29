"""Pydantic response models for the QU.I.R.K. dashboard API.

These models define the contract between FastAPI and the React frontend.
TypeScript types in src/dashboard/src/types/api.ts must mirror these exactly.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# SCORE-03 / D-03a: the single stamping contract that attaches a UTC offset
# to every instant-bearing field at the JSON serialization boundary only —
# see quirk/dashboard/api/_timestamp_utils.py for the full rationale.
from ._timestamp_utils import UTCDateTime
from .openapi_spec_input import MAX_UPLOAD_B64_CHARS as _OPENAPI_UPLOAD_B64_MAX
from .openapi_spec_input import validate_spec_url_shape

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str  # "ok"


class ConfigResponse(BaseModel):
    vertical: str  # "general" | "healthcare"


# Phase 192 / PARITY-01: GET /api/config/effective response shapes. Frozen
# interfaces — Plan 10 (scan-new.tsx panel) consumes this shape directly.

class ConfigField(BaseModel):
    name: str
    value: Any
    provenance: Literal["default", "user", "preset"]
    redacted: bool
    credential_status: Optional[Literal["set", "not set"]] = None


class ConfigSection(BaseModel):
    name: str
    title: str
    fields: List[ConfigField]


class ConfigEffectiveResponse(BaseModel):
    vertical: str
    profile: str
    sections: List[ConfigSection]
    raw: dict
    redacted_field_count: int


# 235.3 / D-11 / P-12: POST /api/config/internal-target-check shapes.
class InternalTargetCheckRequest(BaseModel):
    # Connector overlay values, validated by validate_connectors_overlay.
    # C-WR-07: a POST body (CSRF-protected), not GET query parameters.
    connectors: Optional[Dict[str, Any]] = None


class InternalTargetEntry(BaseModel):
    field: str      # "jwt_targets" | "saml_targets" (the policy-gated connector lists)
    preview: str    # the classified URL, redacted via target_outcome.redact_target
    reason: str     # "loopback" | "internal_ip" | "link_local"


class InternalTargetCheckResponse(BaseModel):
    allow_internal_targets: bool
    config_error: Optional[str] = None
    internal: List[InternalTargetEntry] = []
    truncated: bool = False


# Phase 193 / PARITY-02: GET /api/connectors/availability response shapes.
# Frozen interfaces -- plan 04's route and plan 07's React panel consume
# these shapes directly.

class ConnectorAvailabilityEntry(BaseModel):
    flag: str            # "enable_adcs"
    label: str            # "AD CS"
    category: str         # one of the six 193-UI-SPEC categories
    available: bool
    reason: str = ""          # non-empty whenever available is False
    install_hint: str = ""    # verbatim optional_extra.REGISTRY install_hint, "" when none


class ConnectorAvailabilityResponse(BaseModel):
    connectors: List[ConnectorAvailabilityEntry]
    unavailable_count: int


# ---- Score / Confidence ----

class SubScores(BaseModel):
    # Phase 188 SCORE-06 (RQ-3 schema-compatibility check): each subscore is
    # None when compute_readiness_score() excluded that category as
    # unassessed (exclude-and-rescale) rather than a fabricated 0-25 value.
    hygiene: Optional[int] = None
    modern_tls: Optional[int] = None
    identity_trust: Optional[int] = None
    agility_signals: Optional[int] = None
    data_at_rest: Optional[int] = None
    data_in_motion: Optional[int] = None   # NEW — Phase 36 D-06


class ScoreData(BaseModel):
    # Phase 188 SCORE-06 (RQ-3 schema-compatibility check): None means "not
    # computed" — zero domains were assessed (compute_readiness_score()'s
    # explicit honest-absence edge case), never a fabricated 0/100.
    score: Optional[int] = None
    # Phase 194 / D-20: widened from `str` to `Optional[str] = None`. None
    # means "never computed" (the score_raw dict genuinely lacked a rating
    # key) and is NOT the same as a computed "POOR" — the two are now
    # distinguishable to every downstream consumer.
    rating: Optional[str] = None  # EXCELLENT / GOOD / MODERATE / FAIR / POOR / NOT_ASSESSED / None
    # SCORE-04 / D-09/D-10 (184.4): structured cap-reason from
    # compute_readiness_score()'s rating_cap_reason key, mirroring the
    # confidence_formula_version precedent immediately below. None means the
    # band was NOT capped — an absent reason is a positive statement, not
    # missing data.
    rating_cap_reason: Optional[str] = None
    subscores: SubScores
    drivers: List[Dict[str, Any]]
    # Phase 188 SCORE-06 — coverage/version disclosure, additive keys on
    # score_raw. Defaults keep this model backward-compatible for any caller
    # still constructing ScoreData from a pre-188-shaped dict.
    domains_assessed: Optional[int] = None
    domains_total: Optional[int] = None
    score_divisor: Optional[float] = None
    coverage_disclosure: Optional[str] = None
    scoring_version: Optional[str] = None
    scoring_version_note: Optional[str] = None
    # Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
    # under, from quirk.intelligence.calibration's resolver. `calibration_recorded`
    # False means not from the scan's stored row; `calibration_note` then carries
    # "Calibration not recorded for this scan; scored as <profile>." The flag
    # defaults to False (258 review-2 IN-01: an unset flag never reads as
    # recorded); the profile and note default to None (additive).
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None
    # Phase 278 D-16 (SCORE-31): set only when evidence building or scoring
    # raised on the server; the fixed text, never exception text. Distinct from
    # the zero-domains-assessed state, which keeps its own statement.
    not_computed_reason: Optional[str] = None


class ConfidenceData(BaseModel):
    # Phase 278 D-32: None when confidence could not be computed (never 0).
    confidence_score: Optional[int] = None
    confidence_rating: str  # HIGH / MEDIUM / LOW / VERY_LOW / NO_DATA
    # 184.1-06 / SC-3 / D-12: optional-with-default keeps the model backward
    # compatible for callers that do not supply it; None on the compute-failure
    # fallback path (an unmarked response on failure is honest, per D-15).
    confidence_formula_version: Optional[str] = None
    factor_breakdown: Optional[Dict[str, Any]] = None


# ---- Findings ----

# DO NOT UNIFY: dashboard FindingItem uses `remediation` while the risk-engine
# finding dicts (quirk/engine/risk_engine.py _build_finding) use `recommendation`.
# This asymmetry is intentional and pre-existing — the dashboard route in
# routes/scan.py constructs FindingItem from CryptoEndpoint state directly and
# does NOT consume risk-engine dicts. See Phase 48 PATTERNS §3.
class FindingItem(BaseModel):
    id: Optional[int] = None
    host: str
    port: int
    severity: str        # CRITICAL / HIGH / MEDIUM / LOW / INFO
    title: str
    protocol: Optional[str] = None
    description: Optional[str] = None
    remediation: Optional[str] = None
    quantum_risk: Optional[str] = None   # quantum-safety label
    # Phase 279 D-08/D-18: "Vulnerable", "At Risk" or None; set by the server where the text is set.
    quantum_risk_class: Optional[str] = None
    source: Optional[str] = None        # scanner type
    category: Optional[str] = None      # Phase 45 — coverage_gap visibility (Q2)
    # Phase 49 D-02: eager compliance attachment surface (forward-compat
    # for BACK-72 dashboard work; HTML/PDF reports already read from the
    # finding dict directly). Each entry: {framework, control, version,
    # last_verified, source_url}.
    compliance: List[Dict[str, Any]] = []
    # Phase 111 DASH-01: distributed sensor provenance fields (nullable for
    # backward compat — NULL-sensor local scans are unaffected).
    sensor_id: Optional[str] = None
    segment: Optional[str] = None
    # Phase 245 COUNT-08 D-01: per-key/per-cert discriminator. Four families set
    # it (270 D-17): JWKS keys, SAML weak certs, S/MIME certs and ADCS CA/templates.
    instance: Optional[str] = None
    # Phase 272 D-01/D-02: unique within one derived list, stable across
    # re-derivation; set on every item by finding_derivation.assign_finding_keys;
    # never null on any API response.
    finding_key: Optional[str] = None


# Phase 202 (STORY-01, D-06): response payload for GET
# /api/findings/{finding_id}/storyline. This mirrors, field-for-field and in
# the same order, the locked TS interface `FindingStoryline` in
# src/dashboard/src/types/api.ts (202-02) — the TS side declares every field
# `T | null`, never `T?`, so a dropped/omitted key here would introduce a
# silent third state (missing vs. null) the frontend contract does not admit.
# `response_model_exclude_none` and `exclude_none=True` must NEVER be used
# with this model.
#
# `None` is honest absence and must never be rendered as `0` downstream,
# inheriting the contract already documented on `RoadmapNode.score_lift`
# above (schemas.py:495-501). 202-03 populates finding_id/narrative/
# quantum_impact/remediation_guidance only; the six theme_*/finding_position
# fields are declared now and left `None` — 202-05 fills them.
class FindingStoryline(BaseModel):
    # 272 D-08: finding_key follows finding_id; finding_id is null for a
    # finding with no row id (identity and container findings; email, broker,
    # code-signing and bearer findings carry their row id since D-12).
    finding_id: Optional[int] = None
    finding_key: str
    narrative: Optional[str] = None
    quantum_impact: Optional[str] = None
    remediation_guidance: Optional[str] = None
    theme_slug: Optional[str] = None
    theme_title: Optional[str] = None
    theme_score_lift: Optional[int] = None
    theme_finding_count: Optional[int] = None
    theme_closed_count: Optional[int] = None
    finding_position: Optional[int] = None
    # Phase 269 / D-08, amended by Phase 275: closed.  "no_theme" is a real
    # absence (the finding's type maps to no theme); "undeterminable" is a type
    # that has one with no stored link, an unbridged title or a failed join.  The default is the honest answer when nothing set it.
    theme_status: Literal["themed", "no_theme", "undeterminable"] = "undeterminable"


# ---- Certificates ----

class CertItem(BaseModel):
    host: str
    port: int
    cert_subject: Optional[str] = None
    cert_issuer: Optional[str] = None
    cert_not_after: Optional[UTCDateTime] = None
    cert_pubkey_alg: Optional[str] = None
    cert_pubkey_size: Optional[int] = None
    quantum_safety: Optional[str] = None   # Safe / At Risk / Vulnerable / Unknown


# ---- CBOM ----

class CbomComponent(BaseModel):
    algorithm: str
    type: Optional[str] = None        # hash / cipher / kem / signature / etc.
    key_size: Optional[int] = None
    quantum_safety: Optional[str] = None
    source_systems: List[str] = []    # ["host:port", "file/path.py", ...]
    # Phase 111 DASH-01: distributed sensor provenance fields (nullable for
    # backward compat — NULL-sensor local scans are unaffected).
    sensor_id: Optional[str] = None
    segment: Optional[str] = None


class HardwareComponent(BaseModel):
    """Minimal hardware device entry for the CBOM tab Hardware Inventory section.

    CBOM-02 D-02: originally exactly six fields — no SNMP fields, no
    confidence, no fingerprint_method.  sensor_id/segment deferred
    (HardwareDevice has no sensor_id column yet).

    Phase 139 SNMPV3-02: intentionally extends the six-field lock with three
    optional SNMPv3 metadata fields (protocol NAMES only, never secrets) —
    all Optional[str] = None, so existing six-field construction call sites
    remain fully backward-compatible.
    """

    host: str
    port: int
    vendor: str
    model: str
    pqc_status: str
    remediation_tier: str
    snmp_version: Optional[str] = None
    snmp_auth_protocol: Optional[str] = None
    snmp_priv_protocol: Optional[str] = None
    bridge_status: Optional[str] = None  # Phase 140 BRIDGE-03 — dashboard bridge badge
    # Phase 141 OTICS-05/D-12: nullable Modbus/BACnet fingerprint metadata
    modbus_vendor: Optional[str] = None
    modbus_model: Optional[str] = None
    modbus_firmware: Optional[str] = None
    modbus_probe_state: Optional[str] = None
    bacnet_vendor: Optional[str] = None
    bacnet_model: Optional[str] = None
    bacnet_firmware: Optional[str] = None
    bacnet_probe_state: Optional[str] = None


# ---- Identity Findings ----

class IdentityFinding(BaseModel):
    host: str
    port: int
    severity: str            # CRITICAL / HIGH / MEDIUM / LOW / INFO
    title: str
    protocol: Optional[str] = None    # KERBEROS / SAML / DNSSEC
    description: Optional[str] = None
    remediation: Optional[str] = None
    quantum_risk: Optional[str] = None
    quantum_risk_class: Optional[str] = None  # Phase 279 D-08/D-18
    source: Optional[str] = None
    algorithm: str           # e.g. "rc4-hmac", "RSA-1024", "RSASHA1"
    # Phase 245 COUNT-08 D-01: per-key/per-cert discriminator; only JWKS keys and SAML weak certs set it.
    instance: Optional[str] = None
    # Phase 256 AGREE-02: e.g. "coverage_gap" (AD CS escalation checks not LDAP-observable).
    category: Optional[str] = None


class IdentityCheckState(BaseModel):
    """Phase 279 D-17: how many checks of one identity protocol did not finish.

    A count and a fixed protocol name only (T-279-06): row text can come from a pushed
    payload and can hold credentials, so none of it is ever put here.
    """
    protocol: str            # KERBEROS / SAML / JWT / DNSSEC / SMIME / ADCS
    incomplete_count: int    # >= 1; a protocol with none is left out


# ---- Motion Findings (Phase 36 DASH-05) ----

class MotionFinding(BaseModel):
    host: str
    port: int
    severity: str
    title: str
    protocol: Optional[str] = None
    description: Optional[str] = None
    remediation: Optional[str] = None
    quantum_risk: Optional[str] = None
    source: Optional[str] = None
    tls_version: Optional[str] = None
    cipher_suite: Optional[str] = None
    cert_not_after: Optional[str] = None    # ISO date string, not datetime
    plaintext_exposed: bool = False         # NON-OPTIONAL per D-02
    starttls_warning: bool = False          # NON-OPTIONAL per D-02


# ---- DAR Findings (Phase 39 GAP-04) ----

class DarFinding(BaseModel):
    # Universal baseline (matches MotionFinding baseline)
    host: str
    port: int
    severity: str
    title: str
    protocol: Optional[str] = None
    description: Optional[str] = None
    remediation: Optional[str] = None
    quantum_risk: Optional[str] = None
    source: Optional[str] = None

    # Discriminator (D-02)
    category: str  # "database" | "object_storage" | "kubernetes" | "vault"

    # Database fields
    encryption_at_rest: Optional[bool] = None
    tls_in_transit: Optional[bool] = None

    # Object Storage fields
    encryption_mode: Optional[str] = None
    kms_key_id: Optional[str] = None
    public_access: Optional[bool] = None
    versioning: Optional[bool] = None

    # Kubernetes fields
    namespace: Optional[str] = None
    secret_type: Optional[str] = None

    # Phase 235.3 D-10: safe scan_error text for a failed database target
    # (title "<PROTO> connection failed"). None for every healthy finding.
    scan_error: Optional[str] = None
    encryption_provider: Optional[str] = None

    # Vault fields
    seal_type: Optional[str] = None
    auto_unseal: Optional[bool] = None
    mount_type: Optional[str] = None


# ---- Hardware Findings (Phase 128 HWCOMPAT-07) ----

class HardwareFinding(BaseModel):
    # Universal baseline (mirrors MotionFinding / DarFinding baseline)
    host: str
    port: int
    severity: str
    title: str
    description: Optional[str] = None
    remediation: Optional[str] = None
    quantum_risk: Optional[str] = None

    # Hardware-specific fields (D-11)
    vendor: str
    model: Optional[str] = None
    pqc_status: str
    remediation_tier: str
    confidence: str
    fingerprint_method: str
    eol_date: Optional[str] = None
    snmp_version: Optional[str] = None  # Phase 139 SNMPV3-02 — dashboard SNMP badge
    bridge_status: Optional[str] = None  # Phase 140 BRIDGE-03 — dashboard bridge badge
    # Phase 141 OTICS-05/D-12: nullable Modbus/BACnet fingerprint metadata
    modbus_vendor: Optional[str] = None
    modbus_model: Optional[str] = None
    modbus_firmware: Optional[str] = None
    modbus_probe_state: Optional[str] = None
    bacnet_vendor: Optional[str] = None
    bacnet_model: Optional[str] = None
    bacnet_firmware: Optional[str] = None
    bacnet_probe_state: Optional[str] = None
    # Phase 142 CVE-01/D-04/D-08: nullable CVE correlation metadata (advisory-only)
    cve_matches: Optional[list[dict]] = None
    cve_confidence: Optional[str] = None
    cve_attempted: Optional[bool] = None
    # 259 review WR-05: version-ranged entries the device's version could not
    # be compared with (CveMatchResult.not_compared); > 0 with no match renders
    # "version not compared with curated catalog", never "no CVE match".
    cve_not_compared: Optional[int] = None
    # Phase 253 D-06 / A-07: True when this device row came from a
    # --check-in partial re-probe; NULL/absent device rows read as False
    # (mirrors HardwareDriftEventItem.is_partial_scan). Badge, not filter —
    # check-in rows stay on /hardware, just labeled "Check-in".
    is_partial_scan: bool = False


class FleetHardwareFinding(HardwareFinding):
    """One fleet-wide hardware device (Phase 262 D-07/D-08).

    Read-only and advisory-only: never feeds the readiness score. Adds the
    per-row provenance the per-scan ``HardwareFinding`` deliberately lacks.
    ``last_seen_kind`` "unrecorded" means the row was written before 5.33
    (no scan or push key stamped, D-04).
    """
    last_seen_kind: Literal["scan", "check_in", "sensor_push", "unrecorded"]
    scan_run_id: Optional[str] = None
    push_payload_id: Optional[str] = None
    scanned_at: Optional[str] = None


class FleetHardwareResponse(BaseModel):
    """GET /api/hardware/fleet response body (Phase 262 D-07).

    Read-only, advisory-only, fleet-wide (newest successful row per
    host/port across all scans); never feeds the readiness score.
    """
    devices: List[FleetHardwareFinding] = []


# ---- Hardware Lifecycle Drift (Phase 156 HWLC-10/11) ----

# V5 input-validation: the three direction literals a drift event may carry.
# Sourced here (not re-derived) so HardwareDriftEventItem's validator has a
# single place to check against.
DRIFT_DIRECTIONS: tuple[str, ...] = ("improved", "worsened", "neutral")


class HardwareDriftEventItem(BaseModel):
    """One serialized ``HardwareDriftEvent`` row (Phase 155) for the
    dashboard API.

    Deliberately has NO ``severity`` field (D-06): a drift event is a
    lifecycle change, not a scored finding, and must never inherit
    finding-shaped severity semantics that could feed finding-shaped
    sorting/scoring aggregation downstream.
    """
    host: str
    port: int
    event_type: str              # tier_crossing | upstream_mitigated_change | cve_delta | eol_state_change
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    direction: str                # improved | worsened | neutral (D-06 — NOT severity)
    detected_at: str              # ISO 8601
    vendor: Optional[str] = None
    model: Optional[str] = None
    # Phase 159 HWLC-13: True when the triggering HardwareDevice row came
    # from a --check-in partial re-probe; NULL/absent device rows read as
    # False. Badge, not filter (D-159-I) — check-in-sourced drift events
    # keep appearing on every drift surface, just labeled.
    is_partial_scan: bool = False

    @field_validator("direction")
    @classmethod
    def _validate_direction(cls, v: str) -> str:
        if v not in DRIFT_DIRECTIONS:
            raise ValueError(f"direction must be one of {DRIFT_DIRECTIONS}, got {v!r}")
        return v

    @field_validator("event_type")
    @classmethod
    def _validate_event_type(cls, v: str) -> str:
        from quirk.scanner.hardware_drift import EVENT_TYPES
        if v not in EVENT_TYPES:
            raise ValueError(f"event_type must be one of {EVENT_TYPES}, got {v!r}")
        return v


class HardwareDriftResponse(BaseModel):
    """GET /api/hardware/drift response body (HWLC-10)."""
    has_prior_scan: bool
    latest_scan_at: Optional[str] = None
    latest_events: List[HardwareDriftEventItem] = []
    historical_events: List[HardwareDriftEventItem] = []
    historical_truncated: bool = False


# ---- Catalog-Level PQC Vendor Trend Tracking (Phase 160 HWLC-17) ----


class VendorPqcTrendEventItem(BaseModel):
    """One serialized ``VendorPqcTrendEvent`` row for the dashboard API.

    Read-only, advisory-only projection of a confirmed, fleet-wide vendor
    PQC-status transition — never feeds the readiness score. Deliberately
    has NO ``host``/``port`` field (vendor-scoped, not device-scoped) and
    NO score/numeric field.
    """
    vendor: str
    event_type: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    detected_at: UTCDateTime
    confirmed_at: Optional[UTCDateTime] = None


class VendorPqcTrendResponse(BaseModel):
    """GET /api/hardware/vendor-trends response body (Phase 160 HWLC-17).

    Read-only, advisory-only, bounded projection — never feeds the
    readiness score.
    """
    events: List[VendorPqcTrendEventItem] = []
    truncated: bool = False


# ---- Quantum Exposure Map (Phase 195 MAP-02) ----

# V5 input-validation: the closed edge-type vocabulary. 195-SPIKE-DECISION.md
# recorded DECISION: DEFERRED (Tier B / declared_reachability parked for v2),
# so this tuple stays Tier-A-only — do not add "declared_reachability" unless
# a future spike records DECISION: GO.
EDGE_TYPES: tuple[str, ...] = ("key_reuse", "hardware_bridge", "shared_ca")

# Node kinds. "endpoint" is a scanned host:port; "ca" is a certificate-authority
# HUB introduced 2026-09-14 for shared-issuer relationships. The hub shape is
# deliberate: the largest shared-CA group in the reference estate has 10 members,
# and drawing that all-pairs would be 45 edges — re-creating the very edge
# explosion the same-day scoping fix removed. A hub is 10 edges, scales linearly,
# and reads as what it is: one CA, many dependants.
NODE_TYPES: tuple[str, ...] = ("endpoint", "ca")


class ExposureNode(BaseModel):
    """One node in the quantum exposure map (Phase 195 MAP-02).

    Deliberately has NO ``severity``/``score`` field: a node is an endpoint
    or device identity, not a scored finding.
    """
    id: str
    label: str
    is_crown_jewel: bool = False
    # 2026-09-14. Defaults to "endpoint" so every pre-existing caller and stored
    # payload keeps its previous meaning without migration.
    node_type: str = "endpoint"

    @field_validator("node_type")
    @classmethod
    def _validate_node_type(cls, v: str) -> str:
        if v not in NODE_TYPES:
            raise ValueError(f"node_type must be one of {NODE_TYPES}, got {v!r}")
        return v


class ExposureEdge(BaseModel):
    """One VERIFIED relationship edge in the quantum exposure map (D-03).

    Deliberately has NO ``severity`` or ``score`` field (D-11): an exposure
    edge is a verified relationship backed by cited evidence, not a scored
    finding, and must never inherit finding-shaped severity semantics that
    could feed finding-shaped sorting/scoring aggregation downstream.
    """
    source: str
    target: str
    edge_type: str
    evidence: str

    @field_validator("edge_type")
    @classmethod
    def _validate_edge_type(cls, v: str) -> str:
        if v not in EDGE_TYPES:
            raise ValueError(f"edge_type must be one of {EDGE_TYPES}, got {v!r}")
        return v

    @field_validator("evidence")
    @classmethod
    def _validate_evidence(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("evidence must be a non-empty string (D-11)")
        return v


class ExposureMapResponse(BaseModel):
    """GET /api/exposure-map response body (MAP-02).

    Both typed lists are ALWAYS present, default ``[]`` — never omitted,
    never fabricated, even when there are zero verified edges (D-08).

    ``unavailable_reason`` (Phase 195 WR-02, mirroring ``ClosureBurndown``)
    distinguishes a derivation/serialization FAILURE from a genuinely-empty
    but successful derivation. It is ``None`` for a real result (including the
    honest-absence empty map); it is set only when computation failed, so a
    bug can never masquerade as a positive "zero verified exposure" assertion.
    """
    nodes: List[ExposureNode] = []
    edges: List[ExposureEdge] = []
    unavailable_reason: Optional[str] = None


# ---- Roadmap ----

class RoadmapEdge(BaseModel):
    source: str
    target: str
    reason: Optional[str] = None


class RoadmapNode(BaseModel):
    id: str
    title: str
    timeframe: str   # 0-30 days / 31-90 days / 90+ days
    why: Optional[str] = None
    phase: Optional[str] = None   # NOW / NEXT / LATER
    # Phase 181 SURF-03: persisted closure state, joined by slug (never by
    # the display `id` above, which is regenerated per-response and has no
    # stable identity). None when the item has no db-backed lookup available
    # (no db/scan_run_id supplied) or its title maps to no known slug.
    closure_state: Optional[str] = None   # open | closed | not_observed | resurfaced
    slug: Optional[str] = None            # the slug_for_title() join key, or None
    # Phase 201 LIFT-05: advisory point delta this item would add to the
    # readiness score if resolved, joined by `slug` above (never by `id`,
    # which has no stable identity). None is honest absence — the item's
    # resolution cannot be modeled against any key the scorer reads, the
    # scan is unassessed, or the computation failed — and must NEVER be
    # rendered as `0`.
    score_lift: Optional[float] = None


class RoadmapData(BaseModel):
    nodes: List[RoadmapNode]
    edges: List[RoadmapEdge]
    # Phase 278 D-32: set only when evidence building failed, so a page can tell
    # "no roadmap was computed" from "nothing to do". None otherwise.
    not_computed_reason: Optional[str] = None


# ---- Closure Burndown (Phase 181 SURF-03) ----


class BurndownBucket(BaseModel):
    """One per-deadline burndown bucket (mirrors quirk.intelligence.burndown).

    D-36 (burndown.py): buckets OVERLAP by design and are NEVER summed — a
    fingerprint late against both the key-establishment and digital-signature
    deadlines is counted in both. Deliberately NO `total`, NO `percent`, NO
    `severity`, NO `host`, NO `port` field: any aggregate here would
    re-introduce the single-scalar failure CLOSE-03 eliminated, and a
    host/port/severity field would pull this advisory-only payload back
    toward the findings/scoring chokepoint.
    """
    bucket: str                       # "key_establishment" | "digital_signature" | "unmapped"
    date: Optional[str] = None        # "2030-12-31" | "2031-12-31" | None for unmapped
    standard: Optional[str] = None
    fingerprints: int = 0
    open: int = 0
    closed: int = 0
    not_observed: int = 0
    resurfaced: int = 0
    open_like: int = 0


class ClosureBurndown(BaseModel):
    """GET /api/scan/latest `burndown` field (Phase 181 SURF-03).

    Advisory-only, read-only projection of `compute_burndown()`. When no
    `RemediationItemFingerprint` rows exist for the scan, `buckets` is empty
    and `unavailable_reason` explains why — never a zero-filled table, which
    would misread as "nothing to remediate" rather than "not measured".
    """
    buckets: List[BurndownBucket] = []
    unavailable_reason: Optional[str] = None
    # Phase 258 CAL-05 D-10: the persisted scan-level closure refusal key
    # (scan_closure_state.reason_key). Set means the Roadmap renders the
    # refusal sentence instead of a burndown table. None = not refused.
    refusal_reason_key: Optional[str] = None


# ---- Scan Summary ----

class PartialFailureEntry(BaseModel):
    """Phase 67 RESUME-02: one entry per scanner that had a partial failure.

    Sourced from scan_checkpoints.error_summary JSON array.
    stage: inventory|tls|ssh|api|identity|data_at_rest|broker_email|reports
    error_category: exception|missing_extra|missing_binary|
        the four 235.3 coverage-skip categories (internal_target_refused,
        auth_failed, missing_credentials, targets_unreachable), the 238
        unexpected_response category (a target answered with something other
        than the expected document), the 246 scanner_error category (QUIRK's
        own probe library failed, e.g. an sslyze API error), the 247
        invalid_input category (an entry refused as invalid configuration
        before any probe; advisory-only) and target_unanswered
    """
    stage: str
    scanner: str
    error_category: str
    error_message: str
    endpoint_count: int = 0


class ScanMeta(BaseModel):
    scan_id: str          # ISO timestamp of most recent scan
    # Phase 268 D-02 (Pitfall 6): the run key the response was resolved from.
    # On the omitted-scan_id branch it is the latest row's scan_run_id (None
    # only for a NULL-key legacy/sensor session); on the explicit branch it
    # always echoes the requested id after _resolve_scan_endpoints validated
    # it, even when that id resolved NULL-key rows (never None there). Additive:
    # `scan_id` above stays the contract value (MAX(scanned_at)) and does NOT
    # round-trip as ?scan_id=; this field does.
    scan_run_id: Optional[str] = None
    scanned_at: Optional[UTCDateTime] = None
    total_endpoints: int
    total_findings: int


# ---- Scan Coverage (Phase 192 Plan 09 / OBS-02) ----
# Mirrors quirk/reports/coverage.py::load_scan_coverage's frozen payload shape
# verbatim — the dashboard and the report pipeline read the same loader.

class ScanCoveragePhase(BaseModel):
    phase_name: str
    label: str
    status: str
    reason: Optional[str] = None
    detail: Optional[str] = None
    duration_sec: Optional[float] = None


class ScanCoverageResponse(BaseModel):
    recorded: bool
    ran: int
    skipped: int
    phases: List[ScanCoveragePhase]


class ScanLatestResponse(BaseModel):
    meta: ScanMeta
    score: ScoreData
    confidence: ConfidenceData
    findings: List[FindingItem]
    certificates: List[CertItem]
    cbom_components: List[CbomComponent]
    roadmap: RoadmapData
    identity_findings: List[IdentityFinding] = []
    # Phase 279 D-17: per identity protocol, how many checks did not finish (counts only,
    # protocols with none left out, card order). Additive: an older payload without it reads [].
    identity_checks: List[IdentityCheckState] = []
    motion_findings: List[MotionFinding] = []   # NEW — Phase 36 DASH-05
    dar_findings: List[DarFinding] = []          # Phase 39 GAP-04
    hardware_findings: List[HardwareFinding] = []  # Phase 128 HWCOMPAT-07
    hardware_devices: List[HardwareComponent] = []   # Phase 134 CBOM-02
    partial_failures: List[PartialFailureEntry] = []  # Phase 67 RESUME-02
    burndown: Optional[ClosureBurndown] = None        # Phase 181 SURF-03
    # Phase 194 DASH-09 / D-13: count of TLS endpoints excluded from
    # `certificates` because they lacked a cert_subject or carried a
    # scan_error (phantom rows — failed handshakes, not real certificates).
    # Default 0 (not Optional[...] = None) — "nothing excluded" is the
    # honest reading for any caller/fixture that does not set it, mirroring
    # the Phase 188 coverage_disclosure additive-default precedent.
    excluded_cert_count: int = 0
    # Phase 235.3 D-09: phase-coverage block for the scan served, so a page
    # can read its connector's scan_phase_records row. Additive default None
    # (excluded_cert_count precedent); older clients are unaffected.
    coverage: Optional[ScanCoverageResponse] = None
    # Phase 201 LIFT-05: advisory simulation of the readiness score if every
    # modelable roadmap item were resolved. A top-level sibling of `roadmap`
    # — deliberately NOT a field of `ScoreData` — so the ADVISORY-02
    # firewall's real-score-surface assertion stays true and this number can
    # never be mistaken for the actual computed score. None when the scan's
    # current score is None (unassessed) or the projection computation
    # failed; never a fabricated value.
    projected_score: Optional[float] = None
    # Phase 259 D-09 / HWCVE-04: scan-level curated CVE snapshot staleness, so
    # the /print Hardware PQC Advisory can carry the CLI report's staleness
    # caveat without a second fetch. Same calls quirk/reports/writer.py uses
    # (hw_cve.is_cve_table_stale() / CVE_TABLE_META["last_verified"]).
    # Additive defaults (excluded_cert_count precedent).
    cve_snapshot_stale: bool = False
    cve_last_verified: Optional[str] = None


class ScanSession(BaseModel):
    scan_id: str          # ISO timestamp string (matches ScanMeta.scan_id)
    scanned_at: UTCDateTime
    total_endpoints: int
    # Phase 66 UI-HIST-01 additions — all Optional/default for backward compat with ScanSelector
    # 188 review CR-04: mirroring CompareScanSummary.score —
    # None means the scan's score was not computed (zero domains assessed),
    # never a fabricated 0 (which would read as worst-case POOR beside a
    # rating of "NOT_ASSESSED" in the scan-history list).
    # Phase 199 / TRIAGE-10: widened Optional[int] -> Optional[float] — a
    # fractional readiness score (e.g. 71.4) must round-trip unchanged.
    score: Optional[float] = None
    profile: Optional[str] = None
    calibration: Optional[str] = None
    target: Optional[str] = None
    # Phase 250 / A-07 / D-10: the matched ScanJob's id, so the History Clone
    # action can fetch GET /api/jobs/{job_id}/config. None for sessions that
    # have no ScanJob (CLI / imported / reconstructed).
    job_id: Optional[str] = None
    finding_counts: "FindingCounts" = Field(default_factory=lambda: FindingCounts())
    # SCORE-04 / D-07 (184.4-07): the session-history rating and its optional cap
    # reason, mirroring ScoreData.rating / ScoreData.rating_cap_reason (D-09).
    # `rating` defaults to "" (not a real band) for pre-fix rows that somehow
    # bypass scoring; `rating_cap_reason` absent/None means NOT capped.
    rating: str = ""
    rating_cap_reason: Optional[str] = None
    # Phase 237 D-09: 'complete' | 'running' | 'incomplete', from
    # quirk/intelligence/scan_completion.py.
    status: str = "complete"
    # Phase 264 D-06 (SENSOR-10): True when this session's scoring raised. It
    # is a scoring failure, distinct from `status` (completion) and from
    # `score=None` with no flag (not assessed). The row stays in the list with
    # score None and rating "", and its counts are not trusted.
    score_error: bool = False
    # Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
    # under, from quirk.intelligence.calibration's resolver. `calibration_recorded`
    # False means not from the scan's stored row; `calibration_note` then carries
    # "Calibration not recorded for this scan; scored as <profile>." The flag
    # defaults to False (258 review-2 IN-01: an unset flag never reads as
    # recorded); the profile and note default to None (additive).
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None


# Trend Analysis (Phase 31)

class SampleFinding(BaseModel):
    """Mirrors quirk.intelligence.trends.SampleFindingItem.

    ``severity`` is Optional because ``CryptoEndpoint.severity`` is
    ``nullable=True`` (models.py) and is written ONLY by the cloud connectors
    (aws/azure/k8s) — TLS, SSH, container, email, and source endpoints leave it
    NULL, which is correct rather than missing data. ``_sample_findings`` in
    quirk/intelligence/trends.py deliberately includes such rows: "a row is
    included whenever its endpoint identity is in target_keys, regardless of
    its severity (including None)" (D-03). Declaring this ``str`` made the
    schema stricter than the contract it mirrors and 500'd GET /api/trends on
    any database whose endpoints came from non-cloud scanners. Sibling model
    SeverityTransitionResponse below already had this right.
    """

    host: str
    port: Optional[int] = None
    protocol: Optional[str] = None
    severity: Optional[str] = None
    title: Optional[str] = None  # 237-01 additive: finding title (finding-level delta)


class SeverityTransitionResponse(BaseModel):
    """Mirrors quirk.intelligence.trends.SeverityTransitionItem — an endpoint
    whose severity changed between two sessions without its identity
    changing (replaces the old severity-in-key double-count, D-03)."""
    host: str
    port: Optional[int] = None
    protocol: Optional[str] = None
    previous_severity: Optional[str] = None
    current_severity: Optional[str] = None
    title: Optional[str] = None  # 237-01 additive


class TrendReportResponse(BaseModel):
    current_session_ts: Optional[UTCDateTime] = None
    previous_session_ts: Optional[UTCDateTime] = None
    # Phase 199 / TRIAGE-10: widened Optional[int] -> Optional[float] x3 — a
    # fractional readiness score must round-trip unchanged through the trend
    # report, and its delta is real float subtraction, not an int truncation.
    current_score: Optional[float] = None
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    new_high: int = 0
    new_medium: int = 0
    new_low: int = 0
    resolved_high: int = 0
    resolved_medium: int = 0
    resolved_low: int = 0
    scan_errors_new_count: int = 0
    scan_errors_resolved_count: int = 0
    new_findings_sample: List[SampleFinding] = []
    resolved_findings_sample: List[SampleFinding] = []
    severity_transitions: List[SeverityTransitionResponse] = Field(default_factory=list)
    new_total: int = 0
    resolved_total: int = 0
    # Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
    # under, from quirk.intelligence.calibration's resolver. `calibration_recorded`
    # False means not from the scan's stored row; `calibration_note` then carries
    # "Calibration not recorded for this scan; scored as <profile>." The flag
    # defaults to False (258 review-2 IN-01: an unset flag never reads as
    # recorded); the profile and note default to None (additive).
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None
    # 258 review WR-05: the previous session's calibration, and when the two
    # differ, `calibration_change_note` ("Scored under different calibrations
    # (<previous> -> <current>); the score delta is not a like-for-like posture
    # change."), which the Trends page renders verbatim beside the delta.
    previous_calibration_profile: Optional[str] = None
    previous_calibration_recorded: Optional[bool] = None
    calibration_changed: bool = False
    calibration_change_note: Optional[str] = None


# ---- Timeline (Phase 64 TREND-01) ----

class FindingCounts(BaseModel):
    """Severity-bucketed counts for a single scan session.

    Mirrors the bucket keys produced by quirk.intelligence.trends._count_by_bucket
    (CRITICAL/HIGH -> high, MEDIUM -> medium, LOW -> low; INFO excluded).
    """
    high: int = 0
    medium: int = 0
    low: int = 0


# Phase 66 UI-HIST-02: compare endpoint schemas

def _zero_subscores() -> "SubScores":
    return SubScores(hygiene=0, modern_tls=0, identity_trust=0, agility_signals=0)


class CompareScanSummary(BaseModel):
    scan_id: str
    scanned_at: UTCDateTime
    # Phase 188 SCORE-06 (RQ-3 schema-compatibility check): None means the
    # scan's score was not computed (zero domains assessed) -- never a
    # fabricated 0.
    score: Optional[int] = None
    subscores: SubScores = Field(default_factory=_zero_subscores)
    # SCORE-04 / D-07 (184.4-07): per-side rating + optional cap reason, so
    # /compare can prove the two sides' bands independently — a shared or
    # swapped findings basis between sides would otherwise be invisible to
    # any test that only checks the numeric score_delta.
    rating: str = ""
    rating_cap_reason: Optional[str] = None
    # Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
    # under, from quirk.intelligence.calibration's resolver. `calibration_recorded`
    # False means not from the scan's stored row; `calibration_note` then carries
    # "Calibration not recorded for this scan; scored as <profile>." The flag
    # defaults to False (258 review-2 IN-01: an unset flag never reads as
    # recorded); the profile and note default to None (additive).
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None
    # Phase 237 D-09 / 268 D-08: 'complete' | 'running' | 'incomplete', from
    # quirk/intelligence/scan_completion.py. The client withholds numbers for a
    # non-complete side; the server keeps sending them.
    status: str = "complete"


class SubscoreDelta(BaseModel):
    # Phase 188 SCORE-06 (RQ-3 schema-compatibility check): None means the
    # delta could not be computed because the category was unassessed on
    # at least one side being compared -- never a fabricated 0 delta.
    hygiene: Optional[int] = None
    modern_tls: Optional[int] = None
    identity_trust: Optional[int] = None
    agility_signals: Optional[int] = None
    data_at_rest: Optional[int] = None
    data_in_motion: Optional[int] = None


class CompareFinding(BaseModel):
    host: str
    protocol: Optional[str] = None
    severity: str
    description: Optional[str] = None
    # Phase 237 D-04: finding identity (additive, optional).
    port: Optional[int] = None
    title: Optional[str] = None
    # Phase 268 D-12: finding instance (cert serial / JWKS kid / template CN),
    # so same-title rows on one host:port are distinguishable. Additive.
    instance: Optional[str] = None


class CompareEndpoint(BaseModel):
    host: str
    reason: Optional[str] = None


class CompareResponse(BaseModel):
    scan_a: CompareScanSummary
    scan_b: CompareScanSummary
    # Phase 188 SCORE-06 (RQ-3 schema-compatibility check): None means one or
    # both sides had no computed score -- never a fabricated 0 delta.
    score_delta: Optional[int] = None
    subscore_deltas: SubscoreDelta
    added_findings: List[CompareFinding] = []
    removed_findings: List[CompareFinding] = []
    endpoints_only_in_a: List[str] = []
    endpoints_only_in_b: List[str] = []
    changed_endpoints: List[CompareEndpoint] = []
    hardware_drift: List[HardwareDriftEventItem] = []  # Phase 156 HWLC-10/D-04


class TrendSessionPoint(BaseModel):
    """One point on the multi-scan timeline.

    session_ts is an ISO 8601 datetime string (per D-02).
    subscores reuses the existing SubScores model (per D-06).
    """
    session_ts: str
    # Phase 199 / TRIAGE-10: widened from required bare int to Optional[float]
    # — a fractional score (71.4) must survive, and an unassessed session
    # emits None (honest absence) rather than a fabricated 0.
    score: Optional[float] = None
    subscores: SubScores
    finding_counts: FindingCounts
    # Phase 258 CAL-01 D-02 / D-03: the calibration this score was computed
    # under, from quirk.intelligence.calibration's resolver. `calibration_recorded`
    # False means not from the scan's stored row; `calibration_note` then carries
    # "Calibration not recorded for this scan; scored as <profile>." The flag
    # defaults to False (258 review-2 IN-01: an unset flag never reads as
    # recorded); the profile and note default to None (additive).
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None


class TrendTimelineResponse(BaseModel):
    """Response for GET /api/trends/timeline (TREND-01).

    sessions are returned newest-first per D-02; the frontend reverses
    before passing to Recharts.

    Phase 264 D-08 (SENSOR-10): a session whose scoring raised is not plotted
    (a None score already means "not assessed"); it is counted in
    `unscored_sessions` instead.
    """
    sessions: List[TrendSessionPoint] = []
    unscored_sessions: int = 0


# Phase 197 / PARITY-05 / PARITY-06 / D-09: 38-entry hand-written type map for
# the connectors overlay's non-toggle "detail" fields (target lists,
# endpoint/identifier strings, two timeouts, one boolean). Hand-written per
# RESEARCH Pitfall 2 -- `dataclasses.fields(ConnectorsCfg)`'s `field.type`
# carries `Optional[...]`/`List[...]` wrappers that are not directly
# `isinstance`-able, so this maps each field name to its UNWRAPPED wire type.
# The *key-name* allowlist stays reflection-derived from `_KNOWN_CONNECTOR_KEYS`
# (quirk.config) -- only the type mapping itself is hand-written, verified
# live against `ConnectorsCfg` at plan-execution time (197-01-PLAN.md
# field_inventory).
_CONNECTOR_DETAIL_KEY_TYPES: Dict[str, type] = {
    # list[str] (16 + codesign_targets below)
    "jwt_targets": list,
    "container_targets": list,
    "source_targets": list,
    "kerberos_targets": list,
    "saml_targets": list,
    "dnssec_targets": list,
    "smime_targets": list,
    "adcs_targets": list,
    "azure_keyvault_urls": list,
    "pg_targets": list,
    "mysql_targets": list,
    "broker_targets": list,
    "broker_azure_namespaces": list,
    "broker_sqs_regions": list,
    "gke_clusters": list,
    "aks_clusters": list,
    # str (19 + 2 below)
    "aws_region": str,
    "aws_profile": str,
    "aws_endpoint_url": str,
    "azure_subscription_id": str,
    "gcp_project_id": str,
    "dnssec_resolver": str,
    "smime_search_base": str,
    "adcs_search_base": str,
    "adcs_user": str,
    "adcs_ca_file": str,
    "pg_scanner_user": str,
    "pg_scanner_database": str,
    "mysql_scanner_user": str,
    "k8s_provider": str,
    "k8s_cluster_name": str,
    "k8s_namespace": str,
    "k8s_kubeconfig": str,
    "k8s_context": str,
    "vault_addr": str,
    "vault_transit_mount": str,
    # Phase 250 / D-03: Kerberos probe principal + the three code-signing
    # detail keys (enable_codesign is an enable_* toggle, not listed here).
    "kerberos_probe_principal": str,
    "codesign_targets": list,
    "codesign_search_base": str,
    # int (3)
    "smime_timeout": int,
    "adcs_timeout": int,
    "codesign_timeout": int,
    # bool (2)
    "vault_tls_verify": bool,
    "adcs_allow_insecure_password": bool,
}

# gke_clusters / aks_clusters elements are dicts with exactly these string
# keys -- `quirk/scanner/k8s_connector.py` subscripts `cfg["location"]` /
# `cfg["name"]` (GKE) and `cfg["resource_group"]` / `cfg["name"]` (AKS) at
# scan time, so a bare-string element must be rejected here rather than
# raising a late `TypeError` inside the scanner.
_K8S_CLUSTER_DICT_KEYS: Dict[str, frozenset] = {
    "gke_clusters": frozenset({"name", "location"}),
    "aks_clusters": frozenset({"name", "resource_group"}),
}

_CONNECTOR_STR_MAX_LENGTH = 512
_CONNECTOR_LIST_MAX_LENGTH = 256
_CONNECTOR_TIMEOUT_MIN = 1
_CONNECTOR_TIMEOUT_MAX = 300


def validate_credential_names(names: Iterable[str]) -> list:
    """Allow-list credential NAMES (225.1 / D-09, D-24); values are never involved.

    Shared by ``ScanSubmitRequest.credentials`` and the Effective Config
    preview's names-only ``credential_keys`` so the two cannot disagree.
    Rejects unknown names and ``api_token``; caps at 64 entries.
    """
    from quirk.config_redaction import CREDENTIAL_REGISTRY

    names = list(names)
    if len(names) > 64:
        raise ValueError(
            f"credentials payload has {len(names)} entries, more than the 64-entry cap"
        )
    allowed_names = {
        entry.name for entry in CREDENTIAL_REGISTRY if entry.section == "connectors"
    }
    # Phase 193 review CR-03: `username` added -- carries the USM username
    # (identifier, not a secret; lands inline in the job YAML's
    # snmp_v3_credentials fragment, never the subprocess env).
    snmpv3_re = re.compile(r"^snmpv3:.+:(auth|priv|username)$")
    unknown = []
    for key in names:
        if key == "api_token":
            unknown.append(key)
        elif key in allowed_names or key.startswith("broker:") or snmpv3_re.match(key):
            continue
        else:
            unknown.append(key)
    if unknown:
        raise ValueError(f"Unknown credential key(s): {', '.join(sorted(unknown))}")
    return names


def validate_connectors_overlay(v: Optional[dict]) -> Optional[dict]:
    """Single implementation of connectors-overlay validation, shared by
    `ScanSubmitRequest.connectors` (submit, enforcement point a),
    `build_job_config_dict` (job YAML merge, enforcement point b), and
    `GET /api/config/effective`'s `connectors` query param (preview,
    enforcement point c) -- Phase 197 / PARITY-05 / PARITY-06 / D-09/D-10/D-11.

    Widens the pre-Phase-197 enable_*-boolean-only gate to also accept the 38
    residual `connectors.*` detail fields (target lists, endpoint/identifier
    strings, two timeouts, one boolean), while preserving every existing
    guarantee: the DoS length bound, the unknown-key rejection message shape,
    and `enable_*` keys still requiring `bool`. Raises `ValueError` (never
    `HTTPException`) so every caller maps it to its own 422 -- this is the one
    function RESEARCH Pitfall 1's lockstep requirement depends on; widening
    only a subset of the three call sites reproduces exactly the bug this
    function exists to prevent. Never echoes the offending VALUE back in a
    message, only the key name (T-197-03).
    """
    if v is None:
        return v

    # Phase 269 / A-02: the guard lives here, not in a caller, so submit,
    # YAML merge and preview all reject a non-object (a string would
    # otherwise be iterated character by character into the message).
    if not isinstance(v, dict):
        raise ValueError("connectors must be a JSON object of connector overlay values")

    from quirk.config import _KNOWN_CONNECTOR_KEYS

    if len(v) > len(_KNOWN_CONNECTOR_KEYS):
        raise ValueError(
            f"connectors payload has {len(v)} entries, more than the "
            f"{len(_KNOWN_CONNECTOR_KEYS)} known connector fields"
        )
    unknown = sorted(k for k in v if k not in _KNOWN_CONNECTOR_KEYS)
    if unknown:
        raise ValueError(f"Unknown connector key(s): {', '.join(unknown)}")

    # Phase 250 / A-05: old clients may still send the toggles the dashboard
    # no longer offers. Accept, strip, warn (key only, never the value) here
    # so submit, YAML merge and preview stay in lockstep.
    from quirk.dashboard.api.connector_availability import DASHBOARD_HIDDEN_TOGGLES

    hidden = sorted(k for k in v if k in DASHBOARD_HIDDEN_TOGGLES)
    if hidden:
        v = {k: val for k, val in v.items() if k not in DASHBOARD_HIDDEN_TOGGLES}
        for key in hidden:
            logger.warning("connectors.%s is not a dashboard control and was ignored", key)

    for key, value in v.items():
        if key.startswith("enable_"):
            if not isinstance(value, bool):
                raise ValueError(f"{key!r} must be a boolean toggle")
            continue

        # D-04 boundary: true secrets (adcs_password, vault_token,
        # pg_scanner_password, mysql_scanner_password, snmp_community) and
        # snmp_v3_credentials / _user_set_fields are real ConnectorsCfg
        # fields but are NOT detail fields this overlay carries -- secrets
        # ride the Phase-193 env-var path only, never this overlay.
        # Phase 250 / D-03: kerberos_probe_principal and codesign_targets /
        # codesign_search_base / codesign_timeout are now detail fields.
        if key not in _CONNECTOR_DETAIL_KEY_TYPES:
            raise ValueError(
                f"{key!r} is not a recognized connector overlay field (must "
                "be a known enable_* toggle or one of the supported "
                "connector detail fields)"
            )

        expected = _CONNECTOR_DETAIL_KEY_TYPES[key]

        if expected is bool:
            if not isinstance(value, bool):
                raise ValueError(f"{key!r} must be a boolean")
        elif expected is int:
            # isinstance(True, int) is True in Python -- explicitly reject bool.
            if type(value) is bool or not isinstance(value, int):
                raise ValueError(f"{key!r} must be an integer")
            if not (_CONNECTOR_TIMEOUT_MIN <= value <= _CONNECTOR_TIMEOUT_MAX):
                raise ValueError(
                    f"{key!r} must be between {_CONNECTOR_TIMEOUT_MIN} and "
                    f"{_CONNECTOR_TIMEOUT_MAX}"
                )
        elif expected is str:
            if not isinstance(value, str):
                raise ValueError(f"{key!r} must be a string")
            if len(value) > _CONNECTOR_STR_MAX_LENGTH:
                raise ValueError(
                    f"{key!r} must be at most {_CONNECTOR_STR_MAX_LENGTH} characters"
                )
            # Phase 250 / D-03: ConnectorsCfg's loader refuses a blank
            # principal (config_from_dict), so the overlay refuses it too
            # rather than failing late inside run_scan.
            if key == "kerberos_probe_principal" and not value.strip():
                raise ValueError(f"{key!r} must be a non-empty principal")
            # 266-06 D-21: same backslash rule as the YAML loader
            # (config.py), so the GUI cannot set a principal impacket would
            # probe under a different name.  The value is not echoed.
            if key == "kerberos_probe_principal" and "\\" in value:
                raise ValueError(
                    f"{key!r} must not contain a backslash (impacket reads it "
                    "as an escape); use \"Administrator\" or "
                    "\"Administrator@REALM\""
                )
        elif expected is list:
            if not isinstance(value, list):
                raise ValueError(f"{key!r} must be a list")
            if len(value) > _CONNECTOR_LIST_MAX_LENGTH:
                raise ValueError(
                    f"{key!r} must have at most {_CONNECTOR_LIST_MAX_LENGTH} elements"
                )
            dict_keys = _K8S_CLUSTER_DICT_KEYS.get(key)
            if dict_keys is not None:
                for element in value:
                    if (
                        not isinstance(element, dict)
                        or set(element.keys()) != dict_keys
                        or not all(isinstance(val, str) for val in element.values())
                    ):
                        raise ValueError(
                            f"{key!r} elements must be objects with keys "
                            f"{sorted(dict_keys)} and string values"
                        )
                    for field_name, field_value in element.items():
                        if len(field_value) > _CONNECTOR_STR_MAX_LENGTH:
                            raise ValueError(
                                f"{key!r} element {field_name!r} must be at most "
                                f"{_CONNECTOR_STR_MAX_LENGTH} characters"
                            )
            else:
                for element in value:
                    if not isinstance(element, str):
                        raise ValueError(f"{key!r} elements must be strings")
                    if len(element) > _CONNECTOR_STR_MAX_LENGTH:
                        raise ValueError(
                            f"{key!r} elements must be at most "
                            f"{_CONNECTOR_STR_MAX_LENGTH} characters"
                        )
        else:  # pragma: no cover -- defensive, every mapped type is handled above
            raise ValueError(f"{key!r} has an unsupported type mapping")

    return v


# Phase 250 / PARITY-10 / D-01 / D-02 / A-03: per-scan target filters and
# "Report details" assessment fields. One implementation each, shared by
# ScanSubmitRequest (submit) and GET /api/config/effective (preview) so the
# two can never disagree (Phase 197 lockstep). Messages name the field,
# never the submitted value (T-197-03 / T-250-12).
_TARGET_LIST_MAX_ENTRIES = 1024
_TARGET_ENTRY_MAX_LENGTH = 253
_CROWN_JEWELS_MAX_ENTRIES = 256
_ASSESSMENT_TEXT_MAX_LENGTH = 200
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9_]([A-Za-z0-9_.-]*[A-Za-z0-9_])?\.?$")


def _strip_control_chars(value: str) -> str:
    return _CONTROL_CHARS_RE.sub("", value).strip()


def _clean_target_entries(field_name: str, entries: Any) -> List[str]:
    if not isinstance(entries, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if len(entries) > _TARGET_LIST_MAX_ENTRIES:
        raise ValueError(
            f"{field_name} must have at most {_TARGET_LIST_MAX_ENTRIES} entries"
        )
    cleaned: List[str] = []
    for entry in entries:
        if not isinstance(entry, str):
            raise ValueError(f"{field_name} entries must be strings")
        if len(entry) > _TARGET_ENTRY_MAX_LENGTH:
            raise ValueError(
                f"{field_name} entries must be at most "
                f"{_TARGET_ENTRY_MAX_LENGTH} characters"
            )
        text = entry.strip()
        if not text:
            continue
        if _CONTROL_CHARS_RE.search(text):
            raise ValueError(f"{field_name} entries must not contain control characters")
        cleaned.append(text)
    return cleaned


def validate_exclude_ips(entries: Optional[list]) -> Optional[List[str]]:
    """Validate ``targets.exclude_ips`` with ``build_exclude_matcher`` semantics
    (single IP, CIDR parsed with strict=False, or a hostname). Unlike the
    matcher, which ignores a bad '/' entry with a warning, the dashboard
    refuses it at the boundary."""
    if entries is None:
        return None
    import ipaddress

    cleaned = _clean_target_entries("exclude_ips", entries)
    for text in cleaned:
        try:
            ipaddress.ip_network(text, strict=False)
            continue
        except ValueError:
            pass
        if "/" in text:
            raise ValueError(
                "exclude_ips contains an entry with '/' that is not a valid "
                "network (use IP/prefix such as 10.0.0.0/24)"
            )
        if not _HOSTNAME_RE.match(text):
            raise ValueError(
                "exclude_ips entries must be an IP address, a CIDR range or a hostname"
            )
    return cleaned


def validate_include_ips(entries: Optional[list]) -> Optional[List[str]]:
    """Validate ``targets.include_ips``: single IPs or hostnames only (the
    scanner consumes them as single hosts). A CIDR belongs in Targets."""
    if entries is None:
        return None
    import ipaddress

    cleaned = _clean_target_entries("include_ips", entries)
    for text in cleaned:
        if "/" in text:
            raise ValueError(
                "include_ips entries must be single IP addresses or hostnames; "
                "put CIDR ranges in Targets"
            )
        try:
            ipaddress.ip_address(text)
            continue
        except ValueError:
            pass
        if not _HOSTNAME_RE.match(text):
            raise ValueError(
                "include_ips entries must be an IP address or a hostname"
            )
    return cleaned


class JobConfigResponse(BaseModel):
    """GET /api/jobs/{job_id}/config (Phase 250 / D-09): the redacted job YAML,
    the New Scan form state it maps back to, and what was left out."""

    config: Dict[str, Any]
    form: Dict[str, Any]
    notices: Dict[str, bool]


class AssessmentFields(BaseModel):
    """Per-scan "Report details" overlay (Phase 250 / D-02 / A-03).

    ``extra="forbid"``: an unknown key 422s. Unset or blank fields are left
    out of the job YAML so today's defaults (jobs.py) stay in force.
    ``data_classification`` stays on ``AdvancedScanFields`` (Phase 194).
    """
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    report_owner: Optional[str] = None
    timezone: Optional[str] = None
    crown_jewels: Optional[List[str]] = None

    @field_validator("name", "report_owner", mode="before")
    @classmethod
    def _clean_text(cls, v: Any, info) -> Optional[str]:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError(f"{info.field_name} must be a string")
        cleaned = _strip_control_chars(v)
        if len(cleaned) > _ASSESSMENT_TEXT_MAX_LENGTH:
            raise ValueError(
                f"{info.field_name} must be at most "
                f"{_ASSESSMENT_TEXT_MAX_LENGTH} characters"
            )
        return cleaned or None

    @field_validator("timezone", mode="before")
    @classmethod
    def _valid_timezone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("timezone must be a string")
        text = v.strip()
        if not text:
            return None
        from zoneinfo import ZoneInfo

        try:
            ZoneInfo(text)
        except Exception:  # ZoneInfoNotFoundError, ValueError, OSError
            raise ValueError("timezone is not a recognized IANA time zone name") from None
        return text

    @field_validator("crown_jewels", mode="before")
    @classmethod
    def _clean_crown_jewels(cls, v: Any) -> Optional[List[str]]:
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("crown_jewels must be a list of strings")
        if len(v) > _CROWN_JEWELS_MAX_ENTRIES:
            raise ValueError(
                f"crown_jewels must have at most {_CROWN_JEWELS_MAX_ENTRIES} entries"
            )
        cleaned: List[str] = []
        for entry in v:
            if not isinstance(entry, str):
                raise ValueError("crown_jewels entries must be strings")
            if len(entry) > _TARGET_ENTRY_MAX_LENGTH:
                raise ValueError(
                    f"crown_jewels entries must be at most "
                    f"{_TARGET_ENTRY_MAX_LENGTH} characters"
                )
            text = _strip_control_chars(entry)
            if text:
                cleaned.append(text)
        return cleaned


# Phase 194 / PARITY-04 / D-01 / D-02 / D-13-precedent: advanced scan-behavior
# field overlay. Mirrors ScanSubmitRequest.connectors' delta-only shape
# (Phase 193 / PARITY-02 / D-13) but is `extra="forbid"` rather than
# `extra="ignore"` -- an unrecognized advanced key must 422 at the request
# boundary rather than being silently dropped (D-03).
class AdvancedScanFields(BaseModel):
    """POST /api/jobs `advanced` field + GET /api/config/effective `advanced`
    query param. Delta-only (D-02): only fields the operator actually set are
    read via `model_dump(exclude_unset=True)` in
    `quirk.dashboard.api.routes.jobs.build_advanced_overlays` -- an unset
    field never reaches the job YAML.

    `tls_enum_mode` deliberately excludes the disabled mode value (D-19):
    `tls_scanner.py`'s `enumerate_tls_capabilities` call site coerces any
    value not in the fast/deep pair to fast, so offering the disabled value
    here would be a silent no-op rather than a real behavior change --
    rejected 422 instead via the tighter two-value Literal below.

    `data_classification`'s 4-value vocabulary matches
    `quirk.interactive._DATA_CLASS_MAP` (D-21) -- no fifth tier exists
    anywhere in this codebase.

    A field naming the SSH port list deliberately does not exist (D-18) --
    it has no CLI or scanner counterpart and is out of scope, filed as
    backlog 999.106.

    Phase 198 / PARITY-08 / PARITY-09 / D-01..D-04/D-09/D-11: extended from 8
    to 27 fields to close the 999.104 Tier 3 scan-behavior residue --

    - 11 new per-scanner timeout fields (D-01) and 2 retry backoff fields
      (D-01), bounded `ge=1, le=600` for timeouts and `gt=0` for backoffs
      (D-11). The 3 ALREADY-SHIPPED timeout fields immediately below
      (`timeout_default_seconds`, `timeout_tls_seconds`,
      `timeout_ssh_seconds`) deliberately KEEP their 1-300 bound -- D-11
      scopes 1-600 to the 19 NEW fields only; this asymmetry is intentional,
      not a bug.
    - 5 new concurrency fields (D-02), bounded `ge=1, le=500` (D-11).
      **D-02 finding, recorded verbatim per phase plan**: REQUIREMENTS.md's
      PARITY-09 text says "four concurrency knobs", but a live read of
      `quirk.config.ScanCfg` and `194-PARITY-AUDIT.md` both independently
      enumerate FIVE (`scan.concurrency`, `fingerprint_concurrency`,
      `tls_concurrency`, `ssh_concurrency`, `motion_concurrency`). All five
      are in scope per D-02 -- the requirement's count is stale, not this
      model's scope.
    - `tls_designated_ports` (D-03): a port-spec string in, parsed by the
      same `parse_port_spec` the existing `ports_tls` field already uses --
      no second parser.
    - **D-04 intentional non-fields** (no field exists on this model for the
      following three `ScanCfg` fields, by design, and none is a gap):
      `scan.hardware_history_retention_days` and
      `scan.hardware_drift_event_retention_days` are set on the Server
      Settings page (ADMIN-04), injected into the job YAML by the server
      block, and never operator-submittable per scan.
      `scan.openapi_spec_path` is set on New Scan through the
      `openapi_spec_url` / `openapi_spec_upload` request fields (Phase 250
      D-04); a raw server path stays YAML-only (path-traversal surface, same
      rationale class as `assessment.logo_path`).
    - Phase 249 D-03: `retry_count`, `retry_backoff_base_seconds` and
      `retry_backoff_max_seconds` are DEPRECATED -- accepted so old saved
      jobs and clones never 422, ignored by `build_advanced_overlays`
      (scan.retry is retired). The base <= max validator was removed.
    """

    model_config = ConfigDict(extra="forbid")

    ports_tls: Optional[str] = Field(None, max_length=512)
    tls_enum_mode: Optional[Literal["fast", "deep"]] = None
    include_sni: Optional[bool] = None
    timeout_default_seconds: Optional[int] = Field(None, ge=1, le=300)
    timeout_tls_seconds: Optional[int] = Field(None, ge=1, le=300)
    timeout_ssh_seconds: Optional[int] = Field(None, ge=1, le=300)
    retry_count: Optional[int] = Field(
        None, ge=0, le=10,
        description="Deprecated: accepted for old saved jobs; ignored (scan.retry retired).",
    )
    data_classification: Optional[
        Literal["public", "internal", "confidential", "regulated"]
    ] = None

    # Phase 198 / D-01 / D-11: 11 new per-scanner timeout fields, 1-600s
    # (deliberately NOT 1-300 like the 3 pre-existing timeout fields above).
    timeout_fingerprint_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_jwt_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_container_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_source_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_dnssec_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_saml_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_kerberos_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_vault_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_db_connect_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_broker_seconds: Optional[int] = Field(None, ge=1, le=600)
    timeout_email_seconds: Optional[int] = Field(None, ge=1, le=600)

    # Phase 198 / D-01 / D-11: retry backoff pair, floats > 0.
    # Phase 249 D-03: deprecated, accepted but ignored.
    retry_backoff_base_seconds: Optional[float] = Field(
        None, gt=0,
        description="Deprecated: accepted for old saved jobs; ignored (scan.retry retired).",
    )
    retry_backoff_max_seconds: Optional[float] = Field(
        None, gt=0,
        description="Deprecated: accepted for old saved jobs; ignored (scan.retry retired).",
    )

    # Phase 198 / D-02 / D-11: 5 live-enumerated concurrency knobs, 1-500.
    scan_concurrency: Optional[int] = Field(None, ge=1, le=500)
    fingerprint_concurrency: Optional[int] = Field(None, ge=1, le=500)
    tls_concurrency: Optional[int] = Field(None, ge=1, le=500)
    ssh_concurrency: Optional[int] = Field(None, ge=1, le=500)
    motion_concurrency: Optional[int] = Field(None, ge=1, le=500)

    # Phase 198 / D-03: port-spec string, parsed by parse_port_spec in the
    # mapper -- same treatment as ports_tls above.
    tls_designated_ports: Optional[str] = Field(None, max_length=512)


# Phase 65 UI-SCAN-01: dashboard-initiated scan submission
class OpenApiSpecUpload(BaseModel):
    """Phase 250 / PARITY-10 / D-04, A-07: an OpenAPI spec uploaded from the
    browser as base64 inside the JSON body (fetchApi forces JSON on mutations).

    ``filename`` is display-only and never used to name a stored file.
    ``max_length`` rejects an oversize payload before any base64 decode.
    """
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., min_length=1, max_length=255)
    content_b64: str = Field(..., min_length=1, max_length=_OPENAPI_UPLOAD_B64_MAX)


class ScanSubmitRequest(BaseModel):
    """POST /api/jobs request body. Pydantic is authoritative validation.

    Per Phase 120 / AC-03, ``allow_internal_targets`` is server-policy only and
    sourced from ``quirk.config.SecurityConfig.allow_internal_targets``; any
    client-supplied value is silently dropped via ``extra="ignore"``.

    Phase 193 / PARITY-02 / PARITY-03 (D-11, D-13): ``connectors`` and
    ``credentials`` are deliberately SEPARATE fields, never merged into one
    dict, so a stray log of the connectors toggle map can never leak a
    secret. ``connectors`` is a delta of only the ``enable_*`` toggles the
    operator explicitly touched in this request (D-13) -- it is merged into
    the job's config overlay, never treated as a full replacement of
    ``ConnectorsCfg``. ``credentials`` values are request-scoped only: they
    are never assigned to a ``ScanJob`` column, never written to the job's
    ``config.yaml``, and never passed to a logger (D-11) -- they exist only
    to be injected into the scan subprocess's environment.
    """
    model_config = ConfigDict(extra="ignore")

    targets: str = Field(..., min_length=1, max_length=1024)
    profile: Literal["quick", "standard", "deep"] = "standard"
    calibration: Literal["strict", "balanced", "lenient"] = "balanced"
    enable_nmap: bool = False

    # Phase 121: per-scan port scope control (PORT-03, PORT-04)
    port_scope: Literal["common", "top1000", "all", "custom"] = "top1000"
    custom_ports: Optional[str] = None

    # Phase 193 / PARITY-02 (D-13): delta-only connector toggle overlay, key
    # = enable_* flag name. Phase 197 / PARITY-05 / PARITY-06 / D-09: widened
    # to also carry the 38 residual connectors.* detail fields (target lists,
    # endpoint/identifier strings, two timeouts, one boolean) -- see
    # `validate_connectors_overlay` for the shared type-check body.
    connectors: Optional[
        Dict[str, Union[bool, str, int, List[str], List[dict]]]
    ] = None
    # Phase 193 / PARITY-03 (D-09/D-10/D-11): request-scoped credential
    # values, NEVER persisted -- see class docstring.
    credentials: Optional[Dict[str, str]] = None

    # Phase 194 / PARITY-04 / D-01: delta-only advanced scan-behavior field
    # overlay -- see AdvancedScanFields' own docstring.
    advanced: Optional[AdvancedScanFields] = None

    # Phase 250 / PARITY-10 / D-01: per-scan include/exclude lists (single
    # hosts / IP, CIDR or hostname) and D-02 "Report details" assessment
    # fields. See validate_include_ips / validate_exclude_ips / AssessmentFields.
    include_ips: Optional[List[str]] = None
    exclude_ips: Optional[List[str]] = None
    assessment: Optional[AssessmentFields] = None

    # Phase 250 / PARITY-10 / D-04, A-07: OpenAPI spec by URL or upload. There
    # is deliberately NO path-shaped field (Phase 198 D-04); create_job derives
    # scan.openapi_spec_path server-side. See openapi_spec_input.py.
    openapi_spec_url: Optional[str] = Field(default=None, max_length=2048)
    openapi_spec_upload: Optional[OpenApiSpecUpload] = None

    @field_validator("openapi_spec_url", mode="before")
    @classmethod
    def _validate_openapi_spec_url(cls, v: Any) -> Optional[str]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return validate_spec_url_shape(v)

    @model_validator(mode="after")
    def _openapi_spec_exclusive(self) -> "ScanSubmitRequest":
        if self.openapi_spec_url and self.openapi_spec_upload is not None:
            raise ValueError(
                "openapi_spec_url and openapi_spec_upload are mutually exclusive"
            )
        return self

    @field_validator("include_ips", mode="before")
    @classmethod
    def _validate_include_ips(cls, v: Any) -> Optional[List[str]]:
        return validate_include_ips(v)

    @field_validator("exclude_ips", mode="before")
    @classmethod
    def _validate_exclude_ips(cls, v: Any) -> Optional[List[str]]:
        return validate_exclude_ips(v)

    @field_validator("targets")
    @classmethod
    def no_file_paths(cls, v: str) -> str:
        """Reject @file targets — CLI-only by design (D-05 defense-in-depth)."""
        stripped = v.strip()
        if not stripped:
            raise ValueError("Targets field is required.")
        if stripped.startswith("@"):
            raise ValueError("@file paths are not supported from the dashboard — use the CLI")
        return v

    @field_validator("connectors", mode="before")
    @classmethod
    def known_connector_toggle_keys_only(
        cls, v: Any
    ) -> Optional[Dict[str, Any]]:
        """Thin delegation to the module-level `validate_connectors_overlay`
        (Phase 197 / PARITY-05 / PARITY-06 / D-09) -- the actual
        allowlist/type-check body lives there, not here, so
        `GET /api/config/effective`'s preview path (enforcement point c) and
        `build_job_config_dict`'s job-YAML merge (enforcement point b) can
        reuse the EXACT SAME validation this submit-path validator applies
        (RESEARCH Pitfall 1's lockstep requirement -- widening only a subset
        of the three call sites reproduces the bug this delegation avoids).

        Phase 269 D-10: ``mode="before"`` so this sees the raw submitted
        value (10.0 is not coerced to 10 first), the same input the preview
        passes to the same function.
        """
        return validate_connectors_overlay(v)

    @field_validator("credentials")
    @classmethod
    def known_credential_keys_only(
        cls, v: Optional[Dict[str, str]]
    ) -> Optional[Dict[str, str]]:
        """Allowlist submitted credential names against
        ``CREDENTIAL_REGISTRY`` (D-10), plus the ``broker:<host>`` and
        ``snmpv3:<host>:<auth|priv>`` per-host shapes plan 06 injects.
        Rejects unknown keys and explicitly rejects ``api_token`` -- the
        dashboard's own API token is never a scan-submission credential.
        """
        if v is None:
            return v
        if len(v) > 64:
            raise ValueError(
                f"credentials payload has {len(v)} entries, more than the 64-entry cap"
            )
        for key, value in v.items():
            if len(value) > 4096:
                raise ValueError(
                    f"credential value for {key!r} exceeds the 4096-character cap"
                )
        validate_credential_names(v)
        return v

    @model_validator(mode="after")
    def validate_custom_ports(self) -> "ScanSubmitRequest":
        """Require custom_ports when port_scope is 'custom' (PORT-04)."""
        if self.port_scope == "custom":
            if not self.custom_ports or not self.custom_ports.strip():
                raise ValueError(
                    "custom_ports is required when port_scope is 'custom'"
                )
        return self


# Phase 65 UI-SCAN-02: live scan job status
class JobStatusResponse(BaseModel):
    """GET /api/jobs/{id} response body."""
    job_id: str
    status: str            # queued | running | completed | failed | cancelled
    current_stage: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    scan_run_id: Optional[str] = None
    error_message: Optional[str] = None
    stage_index: int       # 0..7, backend-computed
    stage_total: int = 7
    # Phase 146 DISC-04: nmap discovery batch-progress fields. None until the
    # first discovery batch completes.
    discovery_batch_index: Optional[int] = None
    discovery_batch_total: Optional[int] = None
    discovery_hosts_checked: Optional[int] = None


# ---- Phase 111 DASH-02 / DASH-03: Sensor registry + merge endpoints ----

class SensorRegistryItem(BaseModel):
    """One enrolled sensor with its current push status."""
    sensor_id: str
    segment: str
    sensor_version: Optional[str] = None
    last_push_at: Optional[UTCDateTime] = None
    status: str  # "current" | "stale" | "unknown"
    # True until the sensor has sent a verified push (Sensors page "Push check").
    legacy_input_accepted: bool = True


class SensorRegistryResponse(BaseModel):
    """GET /api/sensor/registry response body."""
    sensors: List[SensorRegistryItem]


class MergeCoverageSkip(BaseModel):
    """Phase 258 CAL-03 D-06: one coverage-skip ADVISORY row pushed by a sensor.

    A skip moves neither score nor subscores (SCORE-15); it is disclosed on the
    merged view so a merged score is not read as full coverage.
    """
    sensor_id: Optional[str] = None  # Phase 258 D-06: pushing sensor
    segment: Optional[str] = None    # Phase 258 D-06: sensor segment label
    host: Optional[str] = None       # Phase 258 D-06: skipped target
    category: str                    # Phase 258 D-06: scan_error_category of the skip


class MergeLatestData(BaseModel):
    """Payload inside MergeLatestResponse when a merge_run row exists."""
    scan_id: Optional[str] = None
    merged_at: Optional[UTCDateTime] = None
    # Phase 199 / TRIAGE-10: widened Optional[int] -> Optional[float] — a
    # fractional overall score must round-trip unchanged.
    score: Optional[float] = None
    endpoint_count: int = 0
    sensor_count: int = 0
    coverage_warning: Optional[Dict[str, Any]] = None
    # Phase 199 / TRIAGE-10: widened Dict[str, int] -> Dict[str, Optional[float]]
    # — a per-segment score can be fractional, or None on scoring failure
    # (honest absence, never a fabricated 0).
    per_segment_scores: Dict[str, Optional[float]] = {}
    # Phase 258 CAL-01 D-04 / A-03: the console calibration this merged view
    # was scored under, recorded on MergeRun. Same semantics as ScoreData.
    calibration_profile: Optional[str] = None
    calibration_recorded: Optional[bool] = False
    calibration_note: Optional[str] = None
    # Phase 258 CAL-03 D-06 / A-04: pushed coverage-skip rows, and the sensors
    # whose push predates skip reporting (schema_version NULL / < 1.2.0), so an
    # older sensor reads "not reported", never "no skips".
    coverage_skips: List[MergeCoverageSkip] = Field(default_factory=list)
    sensors_without_skip_reporting: List[str] = Field(default_factory=list)


class MergeLatestResponse(BaseModel):
    """GET /api/merge/latest response body.

    merge is null when no merge_run row exists yet (first-boot / no merges run).
    """
    merge: Optional[MergeLatestData] = None


# ---- Report Artifact Manifest (Phase 209 / DELIV-01) ----
# GET /api/reports/latest/manifest response shapes. No path-shaped field
# names — the served filenames stay server-side (D-04/D-05); `stamp` is an
# opaque token, not a path.


class ReportFormatAvailability(BaseModel):
    available: bool
    reason: Optional[str] = None


class DoctorCheckOut(BaseModel):
    """One doctor check as plain text (251-04, D-13): no markup, no counts_as_failure."""

    name: str
    status: Literal["ok", "warn", "fail", "n-a"]
    detail: str
    remediation: str
    informational: bool


class DoctorResponse(BaseModel):
    checks: List[DoctorCheckOut]
    checked_at: UTCDateTime


class ReportManifestResponse(BaseModel):
    scan_time: Optional[str] = None
    stamp: Optional[str] = None
    formats: Dict[str, ReportFormatAvailability]
