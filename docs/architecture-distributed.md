# QU.I.R.K. v5.4 — Distributed On-Prem Scanner Architecture

> **Status (added 2026-10-13): historical design record.** This is the v5.4 (Phase 106) design
> contract, kept as written. Its transport and security statements (sections 3 and 6) describe
> the design, not the shipped behaviour. The shipped `POST /api/sensor/push` route authenticates
> each sensor with its own bearer token. For current behaviour see
> [operators-guide.md §8](operators-guide.md#8-distributed-sensor-deployment).

> **Canonical contract.** This document is the single source of truth for the v5.4
> distributed sensor/console architecture. Every downstream phase (107 data-model →
> 108 sensor/WinCI → 109 ingestion → 110 merge → 111 dashboard → 112 chaos-lab/stab)
> cites this doc — by section — as its design contract.
>
> **This phase ships ZERO runtime code.** No schema migrations, no CLI changes, no
> Python files. The entire deliverable is this Markdown document. It LOCKS the
> decisions that would be expensive to change mid-milestone, derived verbatim from
> `106-CONTEXT.md` (decisions D-01..D-15). Where CONTEXT.md and earlier research
> disagree, CONTEXT.md wins.

---

## 1. Overview & design invariants

QU.I.R.K. v5.4 splits the scanner into two cooperating **roles within one package**:

- **Sensor** — runs segment-local scans (TLS, SSH, JWT/API, container, source, KMS),
  signs the results, and pushes them to a console. A sensor may also spool results to a
  file for air-gapped transit.
- **Console** — the existing FastAPI dashboard, extended with an ingest route. It
  authenticates pushes, stores raw payloads, merges the union of all sensor findings,
  and produces the unified CBOM, quantum-readiness score, and remediation roadmap.

### Design invariants (non-negotiable for v5.4)

1. **Sensor/console split, single package.** There is **no package split**. `quirk sensor`
   and `quirk console` are new mode flags dispatched via the same subcommand-intercept
   pattern already used by `serve`, `schedule`, `token`, `export`, and `ticket` in
   `run_scan.py` (subcommand dispatch begins at the `serve` intercept ~L382; `quirk sensor`
   / `quirk console` intercept identically, before scan argparse).
2. **Single-tenant only.** No `tenant_id`, no multi-tenancy. One console serves one
   engagement at a time. (See §9.)
3. **Additive schema only.** No destructive migrations, no Alembic. New columns/tables go
   through the existing `_ensure_columns` helper (`quirk/db.py`, `_ensure_columns` ~L127)
   registered in `_ADDITIVE_MIGRATIONS` (~L172).
4. **NULL `sensor_id` = implicit local sensor.** Existing single-host scans keep working
   unchanged; a row with no `sensor_id` is treated as the local sensor (D-03). Full
   backward compatibility.
5. **OS-agnostic wire contract.** The sensor→console payload carries no OS-specific
   assumptions. The contract is identical for Linux, macOS, and Windows sensors (see §10).
6. **Reuse v5.3 security primitives.** Auth (`require_auth`), timing-safe comparison
   (`hmac.compare_digest`), SSRF allowlist (`validate_external_url`), and exception
   scrubbing (`safe_str()`) are reused — not reinvented.

---

## 2. Topology diagram (Mermaid)

```mermaid
flowchart LR
    subgraph SegA["Segment A (RFC1918)"]
        S1["quirk sensor\n(scan + sign)"]
    end
    subgraph SegB["Segment B (RFC1918)"]
        S2["quirk sensor\n(scan + sign)"]
    end
    subgraph SegC["Air-gapped Segment"]
        S3["quirk sensor\nexport-results -> file"]
    end

    S1 -- "HTTPS push\nzstd + HMAC value" --> ING
    S2 -- "HTTPS push\nzstd + HMAC value" --> ING
    S3 -. "sneakernet file\n(import-results)" .-> ING

    subgraph Console["quirk console (FastAPI dashboard)"]
        ING["Ingest route\nDepends(require_auth)"]
        DB[("SQLite\nsensor_pushes / sensors\nCryptoEndpoint")]
        MERGE["quirk sensor merge\nmerge_scan()"]
        OUT["Unified CBOM +\nreadiness score +\nremediation roadmap"]
        ING --> DB
        DB --> MERGE
        MERGE --> OUT
    end
```

The diagram renders in GitHub and Obsidian. N segment-local sensors push over HTTPS (or
spool to file for air-gapped segments) → console FastAPI ingest → SQLite → manual merge →
unified CBOM/score.

---

## 3. Wire Contract

The sensor→console push carries a single compressed JSON envelope. The console
ingest route, the air-gap `import-results` path, and the Phase 107 `sensor_pushes` table
all consume the **same** schema.

### 3.1 Envelope field table

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `payload_id` | UUID (string) | yes | Unique per push. Console dedups on this → duplicate yields **HTTP 409** (D-07). |
| `pushed_at` | ISO-8601 UTC datetime | yes | Sensor clock at push time. Compared to `received_at` for the ±15-min replay window (HTTPS only, D-08). |
| `received_at` | ISO-8601 UTC datetime | server-set | Console clock at ingest. Sensors send `pushed_at`; the console stamps `received_at`. |
| `schema_version` | string (semver) | yes | Wire-contract version. Skew is **warn-only**, never blocks ingest (D-11). |
| `sensor_version` | string | yes | QU.I.R.K. version of the sensor. Drives the non-blocking skew warning (D-11). |
| `sensor_id` | UUID (string) | yes | Identifies the originating sensor (matches the `sensors` manifest, §6). |
| `segment` | string | yes | Operator label for the network segment (e.g. `dmz`, `prod-east`). |
| `findings` | array of endpoint objects | yes | Every `CryptoEndpoint` data column except `id`, `push_payload_id` and `scan_run_id` (derived from the model in `quirk/sensor_wire.py`); `None`-valued columns are omitted. |

### 3.2 JSON example

`schema_version` `1.1.0` is additive over `1.0.0` (the full column set); the console never gates on it.

```json
{
  "payload_id": "f1a3c0de-4b2e-4d1a-9f3c-7a2b1c0d9e8f",
  "pushed_at": "2026-05-25T16:30:00Z",
  "schema_version": "1.1.0",
  "sensor_version": "5.4.0",
  "sensor_id": "9c2b1a00-1111-2222-3333-444455556666",
  "segment": "prod-east",
  "findings": [
    {
      "host": "10.20.0.15",
      "port": 443,
      "protocol": "TLS1.2",
      "cert_pubkey_alg": "RSA",
      "cert_pubkey_size": 2048,
      "scanned_at": "2026-05-25T16:28:41Z"
    }
  ]
}
```

`received_at` is **not** sent by the sensor — the console assigns it on ingest. It appears
in the stored `sensor_pushes` row and in rejection diagnostics.

### 3.3 Transport

- **HTTPS** to the console ingest route.
- **zstandard level-3** compression (already in the codebase) over the JSON body.
- **httpx** client (already in the codebase; reused — no new HTTP dependency).
- **Application-layer header:** `X-Sensor-Signature: hmac-sha256=<hex>`.
  The sensor computes an HMAC-SHA256 over the request body with a per-sensor key and attaches
  it; the console reads the header and carries the value with the push. There is **NO
  mTLS / PKI** in v5.4 (D-04, §9) — sender authentication rides on the bearer auth of §6
  over TLS.

### 3.4 Air-gap carve-out (D-15)

`quirk sensor export-results` writes the **IDENTICAL** payload — same `payload_id`, same
`schema_version`, same `pushed_at`, same `findings`, same HMAC value, same zstd
compression — to a file instead of pushing it over HTTPS. `quirk console import-results`
reads that file and runs it through the **same ingest + dedup path**. Export is
"push-to-file": one schema, one merge path. The only behavioral difference is the
transport-conditional replay rule (§6): the ±15-min window applies to HTTPS push only;
air-gap import skips the time-window check but **keeps `payload_id` dedup**.

---

## 4. Push sequence diagram (Mermaid)

```mermaid
sequenceDiagram
    participant Sensor as quirk sensor
    participant Console as quirk console (ingest)
    participant DB as SQLite

    Sensor->>Sensor: scan segment -> findings
    Sensor->>Sensor: build envelope (payload_id, pushed_at, ...)
    Sensor->>Sensor: zstd compress + attach HMAC-SHA256 value
    Sensor->>Console: POST /ingest (X-Sensor-Signature, bearer)
    Console->>Console: require_auth (inherited at router level)
    alt body > 10 MB
        Console-->>Sensor: 413 Payload Too Large
    else HTTPS replay outside +/-15 min
        Console-->>Sensor: 4xx reject (echo console_utc)
    else payload_id already seen
        Console-->>Sensor: 409 Conflict (duplicate)
    else accepted
        Console->>DB: insert sensor_pushes row + IntegrationDelivery audit
        Console->>Console: stamp received_at
        Console-->>Sensor: 200 OK
    end
```

The sequence shows the gate order — auth → body-size (413) → replay window (4xx with
`console_utc`) → dedup (409) → accept (200 + audit row).

---

## 5. Data-model keying

### Uniqueness key: `(sensor_id, host, port)`

The endpoint uniqueness key becomes **`(sensor_id, host, port)`** (D-03). This is the
critical fix for the **same-IP collision** pitfall: two different segments can legitimately
both contain `10.0.0.5:443` (RFC1918 ranges repeat across segments). Keying on
`(sensor_id, host, port)` keeps them as two distinct endpoints instead of collapsing them.

### Additive columns on `CryptoEndpoint`

`CryptoEndpoint` (`quirk/models.py`, `class CryptoEndpoint` at L9) gains two **nullable**
columns via the existing additive-migration path (`_ensure_columns` + `_ADDITIVE_MIGRATIONS`
in `quirk/db.py`; no Alembic):

| Column | Type | Nullable | Indexed | Notes |
|--------|------|----------|---------|-------|
| `sensor_id` | String | yes | yes | Originating sensor. **NULL = implicit local sensor** (backward-compatible). |
| `segment` | String | yes | no | Operator segment label, carried for context/reporting. |

A **NULL `sensor_id`** denotes the implicit local sensor — every pre-v5.4 scan row remains
valid and is treated as local. No existing data is rewritten.

### CBOM component identity must include `sensor_id`

`build_cbom` (`quirk/cbom/builder.py`, `def build_cbom` at L445) builds components in a
three-pass walk; Pass-1 dedups algorithms into `algo_registry` (~L461). The **component
identity hash MUST incorporate `sensor_id`** so the same RFC1918 `host:port` discovered in
two segments produces **two distinct components**, not one merged component. Without this,
the merge would silently collapse cross-segment duplicates and undercount the inventory.

---

## 6. Enrollment & auth model

### One-time-use enrollment tokens (D-02)

Sensor enrollment mirrors the existing `token_cmd.py` pattern (`secrets.token_urlsafe(32)`
at L100):

- The console mints a raw token with `secrets.token_urlsafe(32)`.
- Only the **SHA-256 hash** is stored, in a new `sensor_tokens` table. The **raw token is
  never persisted**.
- The token is **one-time-use** — consumed at enrollment, then marked spent. It is **NOT**
  time-windowed.
- On enrollment, the sensor receives its `sensor_id` and the per-sensor key material used
  to compute the `X-Sensor-Signature` HMAC value.

### Enrollment manifest field set (D-13) — feeds the Phase 107 `sensors` table

| Field | Type | Nullable | Notes |
|-------|------|----------|-------|
| `sensor_id` | UUID | no (PK) | Primary key. |
| `segment` | String | no | Network segment label. |
| `engagement` | String | yes | Consulting/client context, in-scope for v5.4. |
| `enrolled_at` | datetime | no | Enrollment time. |
| `last_push_at` | datetime | yes | Updated on each accepted push; drives overdue detection (§7). |
| `expected_cadence_minutes` | int | no | Default **1440** (24h); operator-overridable. |
| `sensor_version` | String | yes | Drives the non-blocking version-skew warning. |

### Auth — inherited `require_auth` (anti-bypass)

The ingest route inherits auth at the **router** level, not per-handler:
`APIRouter(dependencies=[Depends(require_auth)])`. This is the anti-bypass rule — declaring
auth on the router means **every** route under it is protected, so a future handler added to
the router cannot accidentally ship unauthenticated. This reuses
`quirk/dashboard/api/middleware/auth.py` (`def require_auth` at L34), which compares
credentials timing-safely with `hmac.compare_digest` (the empty-string guard + compare at
L54/L61).

### Ingest dedup & replay policy

- **`payload_id` dedup → HTTP 409 (D-07).** A previously-seen `payload_id` is rejected as a
  duplicate.
- **Replay window ±15 min (D-08).** For HTTPS push, `pushed_at` must be within ±15 minutes
  of `received_at`. Outside the window → reject, echoing `console_utc` in the response so the
  operator can diagnose clock skew. Stated as **±15 min** / 15-min window.
- **Transport-conditional carve-out (D-15).** The ±15-min replay window applies to **HTTPS
  push only**. Air-gap `import-results` **SKIPS** the time-window check (sneakernet transit
  may take days) but **KEEPS `payload_id` dedup → 409**. Replay-window is
  transport-conditional, NOT payload-conditional.
- **Body-size limit 10 MB → HTTP 413 (D-09).** FastAPI has no default body-size limit; the
  ingest route enforces a 10 MB cap and returns 413 above it. The sensor runs the same check
  before sending (10 MB compressed, 20 MB uncompressed) and exits 6 without sending or spooling.
- **Retention (D-10).** Accepted `payload_id`s are retained **indefinitely — no TTL / cleanup
  job in v5.4**. Single-tenant on-prem volume is low; revisit in v5.5 only if a deployment
  grows unbounded.
- **Version-skew (D-11) — warn-only.** The Pydantic ingest model uses **`extra='ignore'`**
  (unknown fields dropped for forward-compat). A `schema_version` / `sensor_version` mismatch
  **never blocks ingest** — it surfaces a non-blocking version-skew warning on the sensor
  registry/heartbeat page. This keeps air-gapped or lagging sensors working.
- **Exception scrubbing.** All exception stringification in the ingest path uses `safe_str()`
  (downstream Phase 109) so push errors never leak internal state into audit rows or
  responses.

A per-push `IntegrationDelivery` audit row (`quirk/models.py`, `class IntegrationDelivery`
at L245) is written on accept, reusing the existing audit pattern.

---

## 7. Merge pipeline

### Manual trigger in v5.4 (D-06)

Merge is **operator-invoked** via `quirk sensor merge` (CLI command / console button). The
merge function is built as a **standalone callable, `merge_scan()`**, so a v5.5 automatic
"poll-on-full-check-in" trigger can call it **without refactoring**. No poller or scheduler
state is built in v5.4 — this doc records the seam only.

### Option A unified scoring (D-01)

Merge re-runs the **UNION of all sensor findings** through the **unchanged** engine chain:

```
build_evidence_summary  ->  compute_readiness_score  ->  build_cbom
```

(`compute_readiness_score` at `quirk/intelligence/scoring.py` L119; the six-subscore `/ 1.5`
rollup at ~L290.)

**NEVER average pre-scored sub-results.** Averaging segment scores is mathematically wrong:
the ratio penalties in `compute_readiness_score` use full-population denominators, so a
per-segment score cannot be linearly combined. The correct approach is to pool every
endpoint and score once. A **`per_segment_scores`** breakdown is added **for context only**,
never as a scoring input.

### Coverage-warning & staleness thresholds (D-14)

- Default `expected_cadence_minutes` = **1440** (24h), operator-overridable per sensor.
- A sensor is **overdue** when `now > last_push_at + 2× cadence`.
- Merge emits a **`coverage_warning`** listing overdue `sensor_id`s (or **null** when all
  sensors are current).
- **Partial coverage is scored but ALWAYS flagged** — never silently merged as complete.
- Scan results are flagged **stale after 30 days**.
- All thresholds are operator-overridable.
- **Sensor-local `scanned_at` timestamps are preserved**, never rewritten during merge.

---

## 8. Committed PM decisions

These three were decided by the PM before/at planning and are locked here as the canonical
record (ARCH-03). Each cross-references the section that implements it.

1. **Option A — unified scoring (D-01).** The merge re-runs the **union** of all sensor
   findings through the **unchanged** `compute_readiness_score` engine. This is **NOT** Option
   B (weighted-average of per-segment scores) and **NOT** Option C (weakest-link / minimum).
   Rationale: ratio penalties use full-population denominators, so pre-scored sub-results
   cannot be averaged without producing a wrong number. `per_segment_scores` is kept for
   context only. *(See §7.)*
2. **One-time-use enrollment tokens (D-02).** Tokens are `secrets.token_urlsafe(32)`,
   SHA-256-hashed in `sensor_tokens`, consumed at enrollment. They are **one-time-use**, NOT
   time-windowed. Rationale: a consumed-on-use token cannot be replayed and needs no expiry
   clock to reason about. *(See §6.)*
3. **Windows v5.4 scope = floor-in / ceiling→v5.5 (D-05).** v5.4 commits the Windows
   **floor** (OS-agnostic wire contract + pip-installable, POSIX-free sensor); the Windows
   **ceiling** (frozen EXE, Scheduled Task registration, signed packaging) is deferred to
   v5.5. Rationale: the floor de-risks Windows now without the packaging cost; the ceiling
   waits for an enterprise demand signal. *(See §10.)*

---

## 9. Forbidden additions

Each item below is a **documented architecture violation** if introduced by any downstream
phase. The right column states what v5.4 uses instead.

| Forbidden | Used instead |
|-----------|--------------|
| **Celery** | No async task queue. Merge is the manual `quirk sensor merge` command (§7). |
| **Redis** | No external broker/cache. SQLite + file-per-payload spool. |
| **MQTT / RabbitMQ** | No message bus. Sensors push over HTTPS or spool to file. |
| **PostgreSQL** (Postgres) | SQLite + additive `_ensure_columns` migrations (§5). |
| **JWT per-sensor tokens** | SHA-256-hashed one-time enrollment tokens in `sensor_tokens` (§6). |
| **mTLS / PKI infra** | HMAC-SHA256 application-layer `X-Sensor-Signature` (§3). |
| **`tenant_id`** | Single-tenant only — one console per engagement (§1). |
| **sbommerge** | Re-run `build_cbom` over the union of findings (§7). |
| **CycloneDX CLI merge** | Re-run `build_cbom` over the union of findings (§7). |
| **pywin32 Windows Service** | Windows Scheduled Task in the v5.5 ceiling; OUT entirely for the Service (§10). |

Any downstream phase that introduces one of the left-column items is a **documented
architecture violation** and must be rejected in review.

---

## 10. Windows scope (floor / ceiling)

### Floor (v5.4 — committed)

- **OS-agnostic wire contract** — the §3 payload carries no OS-specific assumptions; a
  Windows sensor pushes the identical envelope as a Linux/macOS sensor.
- **`pip install` on Python 3.11+ with no POSIX dependencies.** The sensor must run on
  stock Windows Python without WSL or Cygwin.
- **POSIX-ism audit** — two concrete targets in `quirk/cli/scheduler_cmd.py`:
  1. The relative `Path("output/scheduled")` (~L136) must become
     `cfg.output_root / "scheduled"` so output is not anchored to a POSIX cwd.
  2. The `signal.signal(signal.SIGTERM, ...)` handler (~L259, alongside the
     `signal.signal(signal.SIGINT, ...)` registration ~L258) must be made
     **platform-conditional** (`SIGTERM` is not available the same way on Windows).
- **`platformdirs`** for data directories (no hardcoded `~/.config` or `/var` paths).
- **`windows-latest` CI smoke job as a HARD gate** — it must NOT be `continue-on-error`.
  A failing Windows smoke job blocks the merge.

### Ceiling (→ v5.5 — deferred)

- Full **PyInstaller** frozen EXE.
- **Windows Scheduled Task** registration for cadence-driven sensor runs.
- Signed packaging.

### Out entirely

- **pywin32 Windows Service** — the Scheduled Task (v5.5 ceiling) covers the v5.4 use case
  without admin elevation, so the Service is never built.

---

## Requirement Coverage

Each v5.4 architecture requirement (REQUIREMENTS.md) maps to the section(s) of this document
that satisfy it. This linkage is the explicit, grep-checkable contract that downstream phases
cite by section.

| Requirement | Covered by | Notes |
|-------------|-----------|-------|
| **ARCH-01** — sensor/console split, wire payload schema, enrollment/auth model, merge pipeline | §1 (split + invariants), §2 (topology), §3 (wire contract), §4 (push sequence), §6 (enrollment & auth), §7 (merge pipeline) | The wire-payload field set (`payload_id`, `pushed_at`, `received_at`, `schema_version`, `sensor_version`) is the §3.1 envelope table. |
| **ARCH-02** — additive data-model design (`sensor_id`/`segment` nullable on `CryptoEndpoint`, NULL = implicit local sensor, `(sensor_id, host, port)` uniqueness key) | §5 (data-model keying) | Also reflected in invariants §1.3–§1.4. |
| **ARCH-03** — committed PM decisions (Option A unified scoring, one-time-use enrollment tokens, Windows floor/ceiling scope) | §8 (committed PM decisions); cross-refs §7 (Option A), §6 (tokens), §10 (Windows floor/ceiling) | §10 carries the Windows half of ARCH-03. |
| **ARCH-04** — enumerated forbidden additions (Celery, Redis, MQTT/RabbitMQ, Postgres, JWT per-sensor tokens, mTLS/PKI, `tenant_id`) | §9 (forbidden additions) | Each forbidden item lists the v5.4-sanctioned alternative. |

---
