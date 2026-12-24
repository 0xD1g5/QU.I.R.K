// Phase 235.3 COVTRUTH-04 / D-09 — phase record -> empty-state text.
import { describe, it, expect } from "vitest"
import {
  emptyStateFor,
  humanSkipReason,
  coverageHeadline,
  isPhaseError,
  phaseRecordText,
  COVERAGE_SKIP_ADVISORY_CATEGORIES,
} from "../coverage-reason"
import type { ScanCoverageResponse, ScanCoveragePhase } from "@/types/api"

function phase(over: Partial<ScanCoveragePhase>): ScanCoveragePhase {
  return {
    phase_name: "db_scanning",
    label: "Database",
    status: "ran",
    reason: null,
    detail: null,
    duration_sec: 1,
    ...over,
  }
}

function cov(phases: ScanCoveragePhase[], recorded = true): ScanCoverageResponse {
  return { recorded, ran: 0, skipped: 0, phases }
}

// UI review fix 2: a machine code followed by a colon (`unexpected_response:`,
// `auth-failed:`), in either spelling.
const RAW_KIND_TOKEN = /\b[a-z]+[-_][a-z]+(?:[-_][a-z]+)*:/

describe("emptyStateFor", () => {
  it("returns the fallback when there is no coverage", () => {
    expect(emptyStateFor(undefined, ["db_scanning"], "FALLBACK")).toBe("FALLBACK")
    expect(emptyStateFor(null, ["db_scanning"], "FALLBACK")).toBe("FALLBACK")
  })

  it("returns the fallback when coverage was not recorded", () => {
    expect(emptyStateFor(cov([phase({})], false), ["db_scanning"], "FALLBACK")).toBe("FALLBACK")
  })

  it("returns the fallback for a disabled-by-config phase", () => {
    const c = cov([phase({ status: "skipped", reason: "disabled-by-config" })])
    expect(emptyStateFor(c, ["db_scanning"], "FALLBACK")).toBe("FALLBACK")
  })

  it("names a missing-credentials skip with its label and detail", () => {
    const c = cov([
      phase({
        phase_name: "s3_scanning",
        label: "Object storage",
        status: "skipped",
        reason: "missing-credentials",
        detail: "1 of 1 targets had no credentials",
      }),
    ])
    expect(emptyStateFor(c, ["s3_scanning"], "FALLBACK")).toBe(
      "Skipped: missing credentials (Object storage) — 1 of 1 targets had no credentials",
    )
  })

  it("explains an internal-target-refused skip as server policy", () => {
    const c = cov([
      phase({ phase_name: "jwt_scanning", label: "JWT", status: "skipped", reason: "internal-target-refused" }),
    ])
    expect(emptyStateFor(c, ["jwt_scanning"], "F")).toContain("internal targets refused by server policy")
  })

  it("mentions only the skipped phase when one of two phases ran", () => {
    const c = cov([
      phase({ phase_name: "s3_scanning", label: "S3" }),
      phase({ phase_name: "blob_scanning", label: "Blob", status: "skipped", reason: "auth-failed" }),
    ])
    const text = emptyStateFor(c, ["s3_scanning", "blob_scanning"], "F")
    expect(text).toContain("credentials rejected (Blob)")
    expect(text).not.toContain("S3")
  })

  it("reports a ran phase with no rows as Ran, 0 results", () => {
    expect(emptyStateFor(cov([phase({})]), ["db_scanning"], "F")).toBe("Ran, 0 results (Database)")
  })

  it("names a phase that raised as failed, never as no target answered", () => {
    // C-WR-04: PhaseRecorder.record_failed writes reason "failed" with the
    // exception text when the phase itself raised.
    const c = cov([
      phase({ status: "skipped", reason: "failed", detail: "ModuleNotFoundError: No module named 'psycopg2'" }),
    ])
    const text = emptyStateFor(c, ["db_scanning"], "F")
    expect(text).toBe(
      "Failed: the scanner stopped with an error (Database) — ModuleNotFoundError: No module named 'psycopg2'",
    )
    expect(text).not.toContain("no target answered")
    expect(text).not.toContain("Skipped")
  })

  it("keeps no target answered for the every-target-unreachable failed row", () => {
    const c = cov([
      phase({
        status: "skipped",
        reason: "failed",
        detail: "2 of 2 targets did not answer: db1:5432 (unreachable: timed out), db2:5432 (unreachable)",
      }),
    ])
    expect(emptyStateFor(c, ["db_scanning"], "F")).toBe(
      "Skipped: no target answered (Database) — 2 of 2 targets did not answer: db1:5432 (timed out), db2:5432 (unreachable)",
    )
  })

  it("returns the fallback when a listed phase is absent from the record", () => {
    expect(emptyStateFor(cov([phase({})]), ["db_scanning", "vault_scanning"], "FALLBACK")).toBe("FALLBACK")
  })
})

describe("humanSkipReason", () => {
  it("maps every skip reason to plain wording and keeps the slug fallback for unknown reasons", () => {
    // Without the detail the two "failed" writers cannot be told apart, so the
    // bare wording claims no cause (C-WR-04).
    expect(humanSkipReason("failed")).toBe("failed or no target answered")
    expect(humanSkipReason("auth-failed")).toBe("credentials rejected")
    expect(humanSkipReason("missing-extra")).toBe("an optional QUIRK component is not installed")
    expect(humanSkipReason("missing-binary")).toBe("a required tool is not installed")
    expect(humanSkipReason("no-eligible-targets")).toBe("no targets were configured for it")
    expect(humanSkipReason("disabled-by-config")).toBe("not enabled in this scan's configuration")
    expect(humanSkipReason("some-future-reason")).toBe("some-future-reason")
    expect(humanSkipReason(null)).toBe("unclassified")
  })

  it("explains an unexpected-response skip without the raw slug", () => {
    // Phase 238 D-10 / UI-SPEC U3: the detail carries the underscore kind, never the slug.
    expect(humanSkipReason("unexpected-response")).toBe(
      "a target answered with something other than the expected document",
    )
    const record = {
      label: "SAML",
      reason: "unexpected-response",
      detail:
        "1 of 1 targets answered with something other than the expected document: https://idp.example/metadata (unexpected_response: not SAML metadata (HTML page))",
    }
    const text = phaseRecordText(record)
    expect(text).toBe(
      "Skipped (SAML) — 1 of 1 targets answered with something other than the expected document: https://idp.example/metadata (not SAML metadata (HTML page))",
    )
    expect(text).not.toContain("unexpected-response")
    expect(text).not.toContain("unexpected_response")
    expect(text).not.toMatch(RAW_KIND_TOKEN)
    expect(text.split("answered with something other than the expected document").length - 1).toBe(1)
    expect(isPhaseError(record)).toBe(false)
  })

  it("explains a scanner-error skip without claiming the target answered", () => {
    // Phase 246 review WR-04: QUIRK's own probe library (sslyze) failed.
    expect(humanSkipReason("scanner-error")).toBe(
      "a target could not be assessed (scanner error)",
    )
    const record = {
      label: "Broker",
      reason: "scanner-error",
      detail:
        "1 of 1 targets could not be assessed (scanner error): h:9093 (scanner_error: TLS not assessed: sslyze API error (reinstall quirk-scanner))",
    }
    const text = phaseRecordText(record)
    expect(text).toBe(
      "Skipped (Broker) — 1 of 1 targets could not be assessed (scanner error): h:9093 (TLS not assessed: sslyze API error (reinstall quirk-scanner))",
    )
    expect(text).not.toContain("scanner_error")
    expect(text).not.toContain("answered")
    expect(isPhaseError(record)).toBe(false)
  })

  it("explains an invalid-config skip without showing the raw outcome code", () => {
    // Phase 247 D-11: a refused entry was never probed.
    expect(humanSkipReason("invalid-config")).toBe(
      "an entry was refused as invalid configuration (never probed)",
    )
    const text = phaseRecordText({
      label: "Kubernetes",
      reason: "invalid-config",
      detail:
        "1 of 1 targets were refused as invalid configuration (never probed): gke-bad (invalid_config: malformed cluster entry)",
    })
    expect(text).toContain("gke-bad (malformed cluster entry)")
    expect(text).not.toContain("invalid_config")
  })

  it("strips every per-target outcome code from a phase record sentence", () => {
    // UI review fix 1/2 (237 lesson 2): `<kind>: ` inside the per-target
    // parentheses is a machine code, so no user-facing sentence shows it.
    const record = {
      label: "JWT",
      reason: "auth-failed",
      detail:
        "2 of 4 targets failed authentication (2 more did not answer for other reasons): https://a.example (auth_failed: HTTP 401: configured credentials rejected), https://b.example (missing_credentials), https://c.example (unexpected_response: HTTP 404), https://d.example (unreachable: timed out)",
    }
    const text = phaseRecordText(record)
    expect(text).toBe(
      "Skipped: credentials rejected (JWT) — 2 of 4 targets failed authentication (2 more did not answer for other reasons): https://a.example (HTTP 401: configured credentials rejected), https://b.example (missing credentials), https://c.example (HTTP 404), https://d.example (timed out)",
    )
    expect(text).not.toMatch(RAW_KIND_TOKEN)
    for (const kind of ["auth_failed", "missing_credentials", "unexpected_response", "unreachable:"]) {
      expect(text).not.toContain(kind)
    }
  })
})

describe("COVERAGE_SKIP_ADVISORY_CATEGORIES", () => {
  it("contains exactly the nine Python categories", () => {
    expect([...COVERAGE_SKIP_ADVISORY_CATEGORIES].sort()).toEqual(
      [
        "auth_failed",
        "internal_target_refused",
        "invalid_input",
        "missing_binary",
        "missing_credentials",
        "missing_extra",
        "scanner_error",
        "targets_unreachable",
        "unexpected_response",
      ],
    )
  })
})

describe("coverageHeadline", () => {
  const ran = { status: "ran", reason: null }
  const off = { status: "skipped", reason: "disabled-by-config" }
  const cred = { status: "skipped", reason: "missing-credentials" }
  const fail = { status: "failed", reason: "error" }

  it("hides the section when every phase ran", () => {
    expect(coverageHeadline([ran, ran]).show).toBe(false)
  })

  it("hides the section when only disabled phases did not run", () => {
    const h = coverageHeadline([ran, ran, off, off, off])
    expect(h.show).toBe(false)
    expect(h.notEnabled).toBe(3)
    expect(h.skipped).toBe(0)
  })

  it("prints skipped and not-enabled counts separately", () => {
    const phases = [...Array(5).fill(ran), cred, cred, ...Array(18).fill(off)]
    const h = coverageHeadline(phases)
    expect(h.show).toBe(true)
    expect(h.headline).toBe("5 ran / 2 skipped / 18 not enabled")
  })

  it("puts failed before not enabled and counts a disabled failed phase as not enabled", () => {
    expect(coverageHeadline([ran, ran, ran, fail, off, off]).headline).toBe(
      "3 ran / 0 skipped / 1 failed / 2 not enabled",
    )
    const h = coverageHeadline([ran, { status: "failed", reason: "disabled-by-config" }])
    expect(h.failed).toBe(0)
    expect(h.notEnabled).toBe(1)
  })
})
