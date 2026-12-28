/**
 * Phase 278 SCORE-31 (D-16, D-17, D-32): a score that could not be computed
 * reads "Not computed" with the API's reason on Executive, /print, Roadmap,
 * Data at Rest and Healthcare, never 0, POOR, null or NaN.
 *
 * The four bodies below are the real GET /api/scan/latest JSON from the route
 * (tests/test_scan_latest_not_computed_278.py's fixture: one undersized-RSA
 * sensor row) in the normal case and with evidence building, scoring and
 * confidence each raising on the server.
 */
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, screen, cleanup, waitFor } from "@testing-library/react"

const REASON = "Score not computed: scoring failed on the server; see the server log."

/* eslint-disable @typescript-eslint/no-explicit-any */
const NORMAL: any = {
  "meta": {
    "scan_id": "2026-12-07T10:00:00",
    "scan_run_id": null,
    "scanned_at": "2026-12-07T10:00:00+00:00",
    "total_endpoints": 1,
    "total_findings": 1
  },
  "score": {
    "score": 61,
    "rating": "MODERATE",
    "rating_cap_reason": "1 open HIGH finding — score limited to 61 (computed 89)",
    "subscores": {
      "hygiene": 25,
      "modern_tls": 25,
      "identity_trust": null,
      "agility_signals": 17,
      "data_at_rest": null,
      "data_in_motion": null
    },
    "drivers": [
      {
        "reason": "Quantum-vulnerable certificate keys (RSA/ECDSA/EdDSA)",
        "points": -8
      }
    ],
    "domains_assessed": 3,
    "domains_total": 6,
    "score_divisor": 0.75,
    "coverage_disclosure": "3 of 6 domains assessed",
    "scoring_version": "4.2",
    "scoring_version_note": "scoring v4.2 — not comparable with v4.1 or earlier scores",
    "calibration_profile": "balanced",
    "calibration_recorded": false,
    "calibration_note": "Calibration not recorded for this scan; scored as balanced.",
    "not_computed_reason": null
  },
  "confidence": {
    "confidence_score": 80,
    "confidence_rating": "MEDIUM",
    "confidence_formula_version": "2.4.0",
    "factor_breakdown": {
      "coverage_ratio": {
        "value": 1.0,
        "weight": 0.35,
        "points": 35.0
      },
      "scan_error_ratio": {
        "value": 0.0,
        "weight": 0.3,
        "points": 30.0
      },
      "unknown_ratio": {
        "value": 0.0,
        "weight": 0.15,
        "points": 15.0
      },
      "tls_enum_coverage_ratio": {
        "value": 0.0,
        "weight": 0.2,
        "points": 0.0
      },
      "high_error_rate_ceiling": {
        "applied": false,
        "threshold": 0.5,
        "ceiling": 59,
        "uncapped_score": 80,
        "rate": 0.0,
        "rate_source": "probe_error"
      }
    }
  },
  "findings": [
    {
      "id": 1,
      "host": "a.example.com",
      "port": 443,
      "severity": "HIGH",
      "title": "TLS certificate uses undersized RSA key",
      "protocol": "TLS",
      "description": "Certificate uses a 1024-bit RSA key, below the classical 2048-bit minimum.",
      "remediation": "RSA-1024 is below the 2048-bit classical minimum. Migrate to RSA-2048+ or ECDSA P-256 immediately.",
      "quantum_risk": "Vulnerable",
      "source": "tls",
      "category": null,
      "compliance": [],
      "sensor_id": "sensor-1",
      "segment": "s1",
      "instance": null,
      "finding_key": "54c8a6f66fdec3b3e18db19ba9b06770e17203aa786dc2ea125130c23df7960d"
    }
  ],
  "certificates": [
    {
      "host": "a.example.com",
      "port": 443,
      "cert_subject": "CN=a.example.com",
      "cert_issuer": null,
      "cert_not_after": null,
      "cert_pubkey_alg": "RSA",
      "cert_pubkey_size": 1024,
      "quantum_safety": "Vulnerable"
    }
  ],
  "cbom_components": [
    {
      "algorithm": "RSA",
      "type": "signature",
      "key_size": 1024,
      "quantum_safety": "Vulnerable",
      "source_systems": [
        "a.example.com:443"
      ],
      "sensor_id": null,
      "segment": "s1"
    }
  ],
  "roadmap": {
    "nodes": [
      {
        "id": "NOW-triage-high-impact-f",
        "title": "Triage high-impact findings",
        "timeframe": "0-30 days",
        "why": "There are 1 high-impact finding(s) requiring immediate remediation sequencing.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "high-impact-findings",
        "score_lift": 14.0
      },
      {
        "id": "NOW-assign-remediation-o",
        "title": "Assign remediation owners and SLAs",
        "timeframe": "0-30 days",
        "why": "Define named owners and SLA targets for each open finding.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "assign-owners-and-slas",
        "score_lift": null
      },
      {
        "id": "NEXT-increase-tls-enumera",
        "title": "Increase TLS enumeration coverage",
        "timeframe": "31-90 days",
        "why": "TLS enum coverage is 0.0%, limiting modernization prioritization accuracy.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "tls-enum-coverage",
        "score_lift": null
      },
      {
        "id": "NEXT-automate-evidence-re",
        "title": "Automate evidence refresh cadence",
        "timeframe": "31-90 days",
        "why": "Run periodic evidence collection and scoring for trend visibility.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "automate-evidence-refresh",
        "score_lift": null
      },
      {
        "id": "LATER-plan-post-quantum-(p",
        "title": "Plan post-quantum (PQC/hybrid) certificate adoption",
        "timeframe": "90+ days",
        "why": "Certificate keys are classical (RSA/ECDSA/EdDSA) or undetermined, and all classical keys are quantum-vulnerable; plan migration to ML-DSA or composite (hybrid) certificates as CA and client support allows. Driver: Quantum-vulnerable certificate keys (RSA/ECDSA/EdDSA).",
        "phase": "LATER",
        "closure_state": null,
        "slug": "ecdsa-adoption-planning",
        "score_lift": 8.0
      },
      {
        "id": "LATER-establish-crypto-gov",
        "title": "Establish crypto governance review",
        "timeframe": "90+ days",
        "why": "Adopt recurring governance checkpoints for roadmap status and exceptions.",
        "phase": "LATER",
        "closure_state": null,
        "slug": "crypto-governance-review",
        "score_lift": null
      }
    ],
    "edges": [
      {
        "source": "NOW-assign-remediation-o",
        "target": "NEXT-increase-tls-enumera",
        "reason": "Phase dependency"
      },
      {
        "source": "NEXT-automate-evidence-re",
        "target": "LATER-plan-post-quantum-(p",
        "reason": "Phase dependency"
      }
    ],
    "not_computed_reason": null
  },
  "identity_findings": [],
  "motion_findings": [],
  "dar_findings": [],
  "hardware_findings": [],
  "hardware_devices": [],
  "partial_failures": [],
  "burndown": {
    "buckets": [],
    "unavailable_reason": "Closure state was not computed for this scan.",
    "refusal_reason_key": null
  },
  "excluded_cert_count": 0,
  "coverage": null,
  "projected_score": 84.0,
  "cve_snapshot_stale": false,
  "cve_last_verified": "2026-12-27"
}

const EVIDENCE_FAILED: any = {
  "meta": {
    "scan_id": "2026-12-07T10:00:00",
    "scan_run_id": null,
    "scanned_at": "2026-12-07T10:00:00+00:00",
    "total_endpoints": 1,
    "total_findings": 1
  },
  "score": {
    "score": null,
    "rating": null,
    "rating_cap_reason": null,
    "subscores": {
      "hygiene": null,
      "modern_tls": null,
      "identity_trust": null,
      "agility_signals": null,
      "data_at_rest": null,
      "data_in_motion": null
    },
    "drivers": [],
    "domains_assessed": null,
    "domains_total": null,
    "score_divisor": null,
    "coverage_disclosure": null,
    "scoring_version": null,
    "scoring_version_note": null,
    "calibration_profile": "balanced",
    "calibration_recorded": false,
    "calibration_note": null,
    "not_computed_reason": "Score not computed: scoring failed on the server; see the server log."
  },
  "confidence": {
    "confidence_score": null,
    "confidence_rating": "NO_DATA",
    "confidence_formula_version": null,
    "factor_breakdown": {}
  },
  "findings": [
    {
      "id": 1,
      "host": "a.example.com",
      "port": 443,
      "severity": "HIGH",
      "title": "TLS certificate uses undersized RSA key",
      "protocol": "TLS",
      "description": "Certificate uses a 1024-bit RSA key, below the classical 2048-bit minimum.",
      "remediation": "RSA-1024 is below the 2048-bit classical minimum. Migrate to RSA-2048+ or ECDSA P-256 immediately.",
      "quantum_risk": "Vulnerable",
      "source": "tls",
      "category": null,
      "compliance": [],
      "sensor_id": "sensor-1",
      "segment": "s1",
      "instance": null,
      "finding_key": "54c8a6f66fdec3b3e18db19ba9b06770e17203aa786dc2ea125130c23df7960d"
    }
  ],
  "certificates": [
    {
      "host": "a.example.com",
      "port": 443,
      "cert_subject": "CN=a.example.com",
      "cert_issuer": null,
      "cert_not_after": null,
      "cert_pubkey_alg": "RSA",
      "cert_pubkey_size": 1024,
      "quantum_safety": "Vulnerable"
    }
  ],
  "cbom_components": [
    {
      "algorithm": "RSA",
      "type": "signature",
      "key_size": 1024,
      "quantum_safety": "Vulnerable",
      "source_systems": [
        "a.example.com:443"
      ],
      "sensor_id": null,
      "segment": "s1"
    }
  ],
  "roadmap": {
    "nodes": [],
    "edges": [],
    "not_computed_reason": "Score not computed: scoring failed on the server; see the server log."
  },
  "identity_findings": [],
  "motion_findings": [],
  "dar_findings": [],
  "hardware_findings": [],
  "hardware_devices": [],
  "partial_failures": [],
  "burndown": {
    "buckets": [],
    "unavailable_reason": "Closure state was not computed for this scan.",
    "refusal_reason_key": null
  },
  "excluded_cert_count": 0,
  "coverage": null,
  "projected_score": null,
  "cve_snapshot_stale": false,
  "cve_last_verified": "2026-12-27"
}

const SCORING_FAILED: any = {
  "meta": {
    "scan_id": "2026-12-07T10:00:00",
    "scan_run_id": null,
    "scanned_at": "2026-12-07T10:00:00+00:00",
    "total_endpoints": 1,
    "total_findings": 1
  },
  "score": {
    "score": null,
    "rating": null,
    "rating_cap_reason": null,
    "subscores": {
      "hygiene": null,
      "modern_tls": null,
      "identity_trust": null,
      "agility_signals": null,
      "data_at_rest": null,
      "data_in_motion": null
    },
    "drivers": [],
    "domains_assessed": null,
    "domains_total": null,
    "score_divisor": null,
    "coverage_disclosure": null,
    "scoring_version": null,
    "scoring_version_note": null,
    "calibration_profile": "balanced",
    "calibration_recorded": false,
    "calibration_note": null,
    "not_computed_reason": "Score not computed: scoring failed on the server; see the server log."
  },
  "confidence": {
    "confidence_score": 80,
    "confidence_rating": "MEDIUM",
    "confidence_formula_version": "2.4.0",
    "factor_breakdown": {
      "coverage_ratio": {
        "value": 1.0,
        "weight": 0.35,
        "points": 35.0
      },
      "scan_error_ratio": {
        "value": 0.0,
        "weight": 0.3,
        "points": 30.0
      },
      "unknown_ratio": {
        "value": 0.0,
        "weight": 0.15,
        "points": 15.0
      },
      "tls_enum_coverage_ratio": {
        "value": 0.0,
        "weight": 0.2,
        "points": 0.0
      },
      "high_error_rate_ceiling": {
        "applied": false,
        "threshold": 0.5,
        "ceiling": 59,
        "uncapped_score": 80,
        "rate": 0.0,
        "rate_source": "probe_error"
      }
    }
  },
  "findings": [
    {
      "id": 1,
      "host": "a.example.com",
      "port": 443,
      "severity": "HIGH",
      "title": "TLS certificate uses undersized RSA key",
      "protocol": "TLS",
      "description": "Certificate uses a 1024-bit RSA key, below the classical 2048-bit minimum.",
      "remediation": "RSA-1024 is below the 2048-bit classical minimum. Migrate to RSA-2048+ or ECDSA P-256 immediately.",
      "quantum_risk": "Vulnerable",
      "source": "tls",
      "category": null,
      "compliance": [],
      "sensor_id": "sensor-1",
      "segment": "s1",
      "instance": null,
      "finding_key": "54c8a6f66fdec3b3e18db19ba9b06770e17203aa786dc2ea125130c23df7960d"
    }
  ],
  "certificates": [
    {
      "host": "a.example.com",
      "port": 443,
      "cert_subject": "CN=a.example.com",
      "cert_issuer": null,
      "cert_not_after": null,
      "cert_pubkey_alg": "RSA",
      "cert_pubkey_size": 1024,
      "quantum_safety": "Vulnerable"
    }
  ],
  "cbom_components": [
    {
      "algorithm": "RSA",
      "type": "signature",
      "key_size": 1024,
      "quantum_safety": "Vulnerable",
      "source_systems": [
        "a.example.com:443"
      ],
      "sensor_id": null,
      "segment": "s1"
    }
  ],
  "roadmap": {
    "nodes": [
      {
        "id": "NOW-triage-high-impact-f",
        "title": "Triage high-impact findings",
        "timeframe": "0-30 days",
        "why": "There are 1 high-impact finding(s) requiring immediate remediation sequencing.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "high-impact-findings",
        "score_lift": null
      },
      {
        "id": "NOW-assign-remediation-o",
        "title": "Assign remediation owners and SLAs",
        "timeframe": "0-30 days",
        "why": "Define named owners and SLA targets for each open finding.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "assign-owners-and-slas",
        "score_lift": null
      },
      {
        "id": "NEXT-increase-tls-enumera",
        "title": "Increase TLS enumeration coverage",
        "timeframe": "31-90 days",
        "why": "TLS enum coverage is 0.0%, limiting modernization prioritization accuracy.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "tls-enum-coverage",
        "score_lift": null
      },
      {
        "id": "NEXT-automate-evidence-re",
        "title": "Automate evidence refresh cadence",
        "timeframe": "31-90 days",
        "why": "Run periodic evidence collection and scoring for trend visibility.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "automate-evidence-refresh",
        "score_lift": null
      },
      {
        "id": "LATER-plan-post-quantum-(p",
        "title": "Plan post-quantum (PQC/hybrid) certificate adoption",
        "timeframe": "90+ days",
        "why": "Certificate keys are classical (RSA/ECDSA/EdDSA) or undetermined, and all classical keys are quantum-vulnerable; plan migration to ML-DSA or composite (hybrid) certificates as CA and client support allows.",
        "phase": "LATER",
        "closure_state": null,
        "slug": "ecdsa-adoption-planning",
        "score_lift": null
      },
      {
        "id": "LATER-establish-crypto-gov",
        "title": "Establish crypto governance review",
        "timeframe": "90+ days",
        "why": "Adopt recurring governance checkpoints for roadmap status and exceptions.",
        "phase": "LATER",
        "closure_state": null,
        "slug": "crypto-governance-review",
        "score_lift": null
      }
    ],
    "edges": [
      {
        "source": "NOW-assign-remediation-o",
        "target": "NEXT-increase-tls-enumera",
        "reason": "Phase dependency"
      },
      {
        "source": "NEXT-automate-evidence-re",
        "target": "LATER-plan-post-quantum-(p",
        "reason": "Phase dependency"
      }
    ],
    "not_computed_reason": null
  },
  "identity_findings": [],
  "motion_findings": [],
  "dar_findings": [],
  "hardware_findings": [],
  "hardware_devices": [],
  "partial_failures": [],
  "burndown": {
    "buckets": [],
    "unavailable_reason": "Closure state was not computed for this scan.",
    "refusal_reason_key": null
  },
  "excluded_cert_count": 0,
  "coverage": null,
  "projected_score": null,
  "cve_snapshot_stale": false,
  "cve_last_verified": "2026-12-27"
}

const CONFIDENCE_FAILED: any = {
  "meta": {
    "scan_id": "2026-12-07T10:00:00",
    "scan_run_id": null,
    "scanned_at": "2026-12-07T10:00:00+00:00",
    "total_endpoints": 1,
    "total_findings": 1
  },
  "score": {
    "score": 61,
    "rating": "MODERATE",
    "rating_cap_reason": "1 open HIGH finding — score limited to 61 (computed 89)",
    "subscores": {
      "hygiene": 25,
      "modern_tls": 25,
      "identity_trust": null,
      "agility_signals": 17,
      "data_at_rest": null,
      "data_in_motion": null
    },
    "drivers": [
      {
        "reason": "Quantum-vulnerable certificate keys (RSA/ECDSA/EdDSA)",
        "points": -8
      }
    ],
    "domains_assessed": 3,
    "domains_total": 6,
    "score_divisor": 0.75,
    "coverage_disclosure": "3 of 6 domains assessed",
    "scoring_version": "4.2",
    "scoring_version_note": "scoring v4.2 — not comparable with v4.1 or earlier scores",
    "calibration_profile": "balanced",
    "calibration_recorded": false,
    "calibration_note": "Calibration not recorded for this scan; scored as balanced.",
    "not_computed_reason": null
  },
  "confidence": {
    "confidence_score": null,
    "confidence_rating": "NO_DATA",
    "confidence_formula_version": null,
    "factor_breakdown": {}
  },
  "findings": [
    {
      "id": 1,
      "host": "a.example.com",
      "port": 443,
      "severity": "HIGH",
      "title": "TLS certificate uses undersized RSA key",
      "protocol": "TLS",
      "description": "Certificate uses a 1024-bit RSA key, below the classical 2048-bit minimum.",
      "remediation": "RSA-1024 is below the 2048-bit classical minimum. Migrate to RSA-2048+ or ECDSA P-256 immediately.",
      "quantum_risk": "Vulnerable",
      "source": "tls",
      "category": null,
      "compliance": [],
      "sensor_id": "sensor-1",
      "segment": "s1",
      "instance": null,
      "finding_key": "54c8a6f66fdec3b3e18db19ba9b06770e17203aa786dc2ea125130c23df7960d"
    }
  ],
  "certificates": [
    {
      "host": "a.example.com",
      "port": 443,
      "cert_subject": "CN=a.example.com",
      "cert_issuer": null,
      "cert_not_after": null,
      "cert_pubkey_alg": "RSA",
      "cert_pubkey_size": 1024,
      "quantum_safety": "Vulnerable"
    }
  ],
  "cbom_components": [
    {
      "algorithm": "RSA",
      "type": "signature",
      "key_size": 1024,
      "quantum_safety": "Vulnerable",
      "source_systems": [
        "a.example.com:443"
      ],
      "sensor_id": null,
      "segment": "s1"
    }
  ],
  "roadmap": {
    "nodes": [
      {
        "id": "NOW-triage-high-impact-f",
        "title": "Triage high-impact findings",
        "timeframe": "0-30 days",
        "why": "There are 1 high-impact finding(s) requiring immediate remediation sequencing.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "high-impact-findings",
        "score_lift": 14.0
      },
      {
        "id": "NOW-assign-remediation-o",
        "title": "Assign remediation owners and SLAs",
        "timeframe": "0-30 days",
        "why": "Define named owners and SLA targets for each open finding.",
        "phase": "NOW",
        "closure_state": null,
        "slug": "assign-owners-and-slas",
        "score_lift": null
      },
      {
        "id": "NEXT-increase-tls-enumera",
        "title": "Increase TLS enumeration coverage",
        "timeframe": "31-90 days",
        "why": "TLS enum coverage is 0.0%, limiting modernization prioritization accuracy.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "tls-enum-coverage",
        "score_lift": null
      },
      {
        "id": "NEXT-automate-evidence-re",
        "title": "Automate evidence refresh cadence",
        "timeframe": "31-90 days",
        "why": "Run periodic evidence collection and scoring for trend visibility.",
        "phase": "NEXT",
        "closure_state": null,
        "slug": "automate-evidence-refresh",
        "score_lift": null
      },
      {
        "id": "LATER-plan-post-quantum-(p",
        "title": "Plan post-quantum (PQC/hybrid) certificate adoption",
        "timeframe": "90+ days",
        "why": "Certificate keys are classical (RSA/ECDSA/EdDSA) or undetermined, and all classical keys are quantum-vulnerable; plan migration to ML-DSA or composite (hybrid) certificates as CA and client support allows. Driver: Quantum-vulnerable certificate keys (RSA/ECDSA/EdDSA).",
        "phase": "LATER",
        "closure_state": null,
        "slug": "ecdsa-adoption-planning",
        "score_lift": 8.0
      },
      {
        "id": "LATER-establish-crypto-gov",
        "title": "Establish crypto governance review",
        "timeframe": "90+ days",
        "why": "Adopt recurring governance checkpoints for roadmap status and exceptions.",
        "phase": "LATER",
        "closure_state": null,
        "slug": "crypto-governance-review",
        "score_lift": null
      }
    ],
    "edges": [
      {
        "source": "NOW-assign-remediation-o",
        "target": "NEXT-increase-tls-enumera",
        "reason": "Phase dependency"
      },
      {
        "source": "NEXT-automate-evidence-re",
        "target": "LATER-plan-post-quantum-(p",
        "reason": "Phase dependency"
      }
    ],
    "not_computed_reason": null
  },
  "identity_findings": [],
  "motion_findings": [],
  "dar_findings": [],
  "hardware_findings": [],
  "hardware_devices": [],
  "partial_failures": [],
  "burndown": {
    "buckets": [],
    "unavailable_reason": "Closure state was not computed for this scan.",
    "refusal_reason_key": null
  },
  "excluded_cert_count": 0,
  "coverage": null,
  "projected_score": 84.0,
  "cve_snapshot_stale": false,
  "cve_last_verified": "2026-12-27"
}
/* eslint-enable @typescript-eslint/no-explicit-any */

let scanDataReturn: { data: unknown; loading: boolean; error: string | null } = {
  data: null,
  loading: true,
  error: null,
}
vi.mock("@/hooks/useScanData", () => ({ useScanData: () => scanDataReturn }))
vi.mock("@/hooks/useMergeLatest", () => ({
  useMergeLatest: () => ({ merge: null, loading: false, error: null }),
}))
vi.mock("@/hooks/useQRAMMPrintData", () => ({
  useQRAMMPrintData: () => ({ scoreResult: null, complianceRows: null, loading: false, error: null }),
}))
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ id: "general", label: "General", Icon: () => null, accentColor: "", navItem: null }),
}))
vi.mock("@/components/RegressionAlertChip", () => ({ RegressionAlertChip: () => null }))
const fetchApiMock = vi.fn().mockImplementation(() =>
  Promise.resolve({ ok: false, status: 404, json: async () => ({}) }),
)
vi.mock("@/lib/api", () => ({ fetchApi: (...args: unknown[]) => fetchApiMock(...args) }))
vi.mock("cytoscape", () => {
  const core = {
    on: vi.fn(),
    edges: vi.fn(() => ({ style: vi.fn() })),
    style: vi.fn(),
    destroy: vi.fn(),
    zoom: vi.fn(() => 1),
    fit: vi.fn(),
  }
  const ctor = vi.fn(() => core) as unknown as { use: (...a: unknown[]) => void }
  ctor.use = vi.fn()
  return { default: ctor }
})
vi.mock("cytoscape-dagre", () => ({ default: {} }))

afterEach(() => {
  cleanup()
  document.body.removeAttribute("data-ready")
})

const FORBIDDEN = [/\bPOOR\b/, /\b0\s*\/\s*100\b/, /\bnull\b/, /\bNaN\b/, /\(null/, /null%/, /undefined/]

function expectNoInventedNumber(container: HTMLElement) {
  const text = container.textContent ?? ""
  for (const re of FORBIDDEN) expect(text, String(re)).not.toMatch(re)
}

async function renderExecutive(data: unknown) {
  scanDataReturn = { data, loading: false, error: null }
  const { ExecutivePage } = await import("@/pages/executive")
  const view = render(<ExecutivePage />)
  await waitFor(() => expect(fetchApiMock).toHaveBeenCalled())
  return view
}

async function renderPrint(data: unknown) {
  scanDataReturn = { data, loading: false, error: null }
  const { PrintPage } = await import("@/pages/print")
  return render(<PrintPage />)
}

describe("Executive page, score not computed (D-17)", () => {
  it.each([["evidence", EVIDENCE_FAILED], ["scoring", SCORING_FAILED]])(
    "%s failure: Not computed and the reason, no gauge, no rating, no projected score",
    async (_name, body) => {
      const { container } = await renderExecutive(body)
      expect(screen.getAllByText("Not computed").length).toBeGreaterThanOrEqual(1)
      expect(screen.getAllByText(REASON).length).toBeGreaterThanOrEqual(1)
      expect(screen.queryByText(/QUANTUM-READY|AT RISK/i)).not.toBeInTheDocument()
      expect(screen.queryByText(/Projected/i)).not.toBeInTheDocument()
      expectNoInventedNumber(container)
    },
  )

  it("evidence failure: confidence reads not computed, not 0% or a level", async () => {
    await renderExecutive(EVIDENCE_FAILED)
    expect(screen.getByText("Confidence not computed")).toBeInTheDocument()
    expect(screen.queryByText(/No Data/)).not.toBeInTheDocument()
  })

  it("confidence failure: the score and its band stay, only confidence is not computed", async () => {
    const { container } = await renderExecutive(CONFIDENCE_FAILED)
    expect(screen.getAllByText("61").length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText("Confidence not computed")).toBeInTheDocument()
    expect(screen.queryByText("Not computed")).not.toBeInTheDocument()
    expect(screen.queryByText(REASON)).not.toBeInTheDocument()
    expectNoInventedNumber(container)
  })

  it("normal response still shows its number and confidence", async () => {
    await renderExecutive(NORMAL)
    expect(screen.getAllByText("61").length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText("Medium Confidence")).toBeInTheDocument()
    expect(screen.queryByText("Not computed")).not.toBeInTheDocument()
  })
})

describe("/print, score not computed (D-17)", () => {
  it.each([["evidence", EVIDENCE_FAILED], ["scoring", SCORING_FAILED]])(
    "%s failure: Not computed, the reason, no (null), no projected score",
    async (_name, body) => {
      const { container } = await renderPrint(body)
      expect(screen.getByText("Not computed")).toBeInTheDocument()
      expect(screen.getAllByText(REASON).length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText("Overall Readiness")).toBeInTheDocument()
      expect(container.textContent).not.toMatch(/Projected score/)
      expectNoInventedNumber(container)
    },
  )

  it("evidence failure: confidence prints as not computed", async () => {
    await renderPrint(EVIDENCE_FAILED)
    expect(screen.getByText("Confidence: not computed")).toBeInTheDocument()
  })

  it("scoring failure: confidence is as in a normal response", async () => {
    await renderPrint(SCORING_FAILED)
    expect(screen.getByText("Confidence: MEDIUM (80%)")).toBeInTheDocument()
  })

  it("confidence failure: the score prints with its band, confidence is not computed", async () => {
    const { container } = await renderPrint(CONFIDENCE_FAILED)
    expect(screen.getByText("61")).toBeInTheDocument()
    expect(screen.getByText("Overall Readiness (MODERATE)")).toBeInTheDocument()
    expect(screen.getByText("Confidence: not computed")).toBeInTheDocument()
    expect(screen.queryByText("Not computed")).not.toBeInTheDocument()
    expectNoInventedNumber(container)
  })

  it("normal response prints its number, rating and confidence", async () => {
    await renderPrint(NORMAL)
    expect(screen.getByText("61")).toBeInTheDocument()
    expect(screen.getByText("Overall Readiness (MODERATE)")).toBeInTheDocument()
    expect(screen.getByText("Confidence: MEDIUM (80%)")).toBeInTheDocument()
  })

  it("evidence failure prints that the roadmap was not computed", async () => {
    await renderPrint(EVIDENCE_FAILED)
    expect(screen.getByText(/Migration roadmap not computed\./)).toBeInTheDocument()
    expect(screen.queryByText(/No migration roadmap generated/)).not.toBeInTheDocument()
  })

  it("scoring failure keeps the items and says why there are no lifts", async () => {
    const { container } = await renderPrint(SCORING_FAILED)
    expect(screen.getByText(/Score lifts not computed\./)).toBeInTheDocument()
    expect(container.textContent).toContain(SCORING_FAILED.roadmap.nodes[0].title)
    expect(container.textContent).not.toMatch(/\+\d+(\.\d+)? pts/)
  })
})

describe("Roadmap page, score not computed (D-32)", () => {
  it("evidence failure says the roadmap was not computed, not 'nothing to do'", async () => {
    scanDataReturn = { data: EVIDENCE_FAILED, loading: false, error: null }
    const { RoadmapPage } = await import("@/pages/roadmap")
    const { container } = render(<RoadmapPage />)
    expect(screen.getByText(/Roadmap not computed\./)).toBeInTheDocument()
    expect(container.textContent).toContain(REASON)
    expect(screen.queryByText(/No remediation items/)).not.toBeInTheDocument()
    expectNoInventedNumber(container)
  })

  it("scoring failure keeps the roadmap and says lifts and projection are missing", async () => {
    scanDataReturn = { data: SCORING_FAILED, loading: false, error: null }
    const { RoadmapPage } = await import("@/pages/roadmap")
    const { container } = render(<RoadmapPage />)
    expect(screen.getByText(/Score lifts and projected score not computed\./)).toBeInTheDocument()
    expect(screen.queryByText("Projected Score")).not.toBeInTheDocument()
    expectNoInventedNumber(container)
  })

  it("normal response shows the projected score and no failure note", async () => {
    scanDataReturn = { data: NORMAL, loading: false, error: null }
    const { RoadmapPage } = await import("@/pages/roadmap")
    render(<RoadmapPage />)
    expect(screen.getByText("Projected Score")).toBeInTheDocument()
    expect(screen.queryByText(/Score lifts and projected score not computed/)).not.toBeInTheDocument()
  })
})

describe("Data at Rest and Healthcare, score not computed (D-17)", () => {
  it.each([["evidence", EVIDENCE_FAILED], ["scoring", SCORING_FAILED]])(
    "%s failure: Data at Rest shows a dash and the reason, no gauge at 0",
    async (_name, body) => {
      scanDataReturn = { data: body, loading: false, error: null }
      const { DataAtRestPage } = await import("@/pages/data-at-rest")
      const { container } = render(<DataAtRestPage />)
      expect(container.textContent).toContain(REASON)
      expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1)
      expectNoInventedNumber(container)
    },
  )

  it("an unassessed data_at_rest subscore is a dash, not a gauge at 0", async () => {
    scanDataReturn = { data: CONFIDENCE_FAILED, loading: false, error: null }
    const { DataAtRestPage } = await import("@/pages/data-at-rest")
    const { container } = render(<DataAtRestPage />)
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1)
    expectNoInventedNumber(container)
  })

  it.each([["evidence", EVIDENCE_FAILED], ["scoring", SCORING_FAILED]])(
    "%s failure: Healthcare shows no risk badge and the reason, never High Risk",
    async (_name, body) => {
      scanDataReturn = { data: body, loading: false, error: null }
      const { HealthcarePage } = await import("@/pages/healthcare")
      const { container } = render(<HealthcarePage />)
      expect(container.textContent).toContain(REASON)
      expect(screen.queryByText("High Risk")).not.toBeInTheDocument()
      expect(screen.queryByText("Low Risk")).not.toBeInTheDocument()
      expectNoInventedNumber(container)
    },
  )
})
