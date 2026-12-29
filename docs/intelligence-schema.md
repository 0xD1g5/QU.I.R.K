# Intelligence JSON Output

Each scan writes `intelligence-<timestamp>.json` in the configured output directory.

## Versioning

- `intelligence_version`: version marker for this file.
- Sourced from `INTELLIGENCE_VERSION = PLATFORM_VERSION` in `quirk/reports/writer.py` — it equals the installed QUIRK package version (for example `5.25.0` for the 5.25.0 release).

## Top-level fields

`quirk/validate.py` (`python -m quirk.validate --output-dir <dir>`) checks the file's required keys. Its `roadmap` check accepts the object `write_reports()` emits (shown below), whose `items` must be a list, and still accepts the older list form, so a freshly written intelligence file validates with no errors. A roadmap object without a list `items` is reported as `intelligence.roadmap.items must be a list`; any other type as `intelligence.roadmap must be a dict with a list 'items' or a legacy list`. The shape documented here is the one `write_reports()` emits. Top-level keys:

- `intelligence_version`: string
- `assessment`: metadata only
  - `name`
  - `owner`
  - `data_classification`
  - `timezone`
- `evidence_summary`: normalized evidence from endpoints + findings
  - protocol counts, plaintext HTTP counts, mTLS signals
  - certificate observation counts (expired/expiring/self-signed, key type counts)
  - scan error and TLS enum coverage metrics, and (evidence schema 1.5.0, 5.30) `probe_error` `{count, rate}`: the scan-error rows that are not advisory-only coverage skips or scanning-host limits (`missing_extra`, `missing_binary`, `internal_target_refused`, `coverage_gap`, `privilege_fallback`), over all rows minus those skip rows. From evidence schema 1.7.0 (confidence formula 2.4.0), `scan_error` `{count, rate}` counts only scanned endpoints: it leaves out `ADVISORY` and `CLOSED` rows (connector skips, an unreached broker target, liveness pre-pass rows, closed ports) and a broker sslyze API-error row (below), and its rate divides by `assessable_endpoint_count`. `probe_error` still counts those `ADVISORY` and `CLOSED` rows unless their category is one of the five above, so the two differ whenever a scan has any of them.
  - (evidence schema 1.6.0, 5.30) `motion_broker_scan_error_count`: broker TLS rows whose sslyze call raised an internal error (`sslyze_fallback` `api_error`, no TLS version). The scorer subtracts it from the broker TLS count in the `data_in_motion` assessed gate; those rows are also left out of `assessable_endpoint_count` and `scan_error`, so they never change the score. They still count in `totals.endpoints`, `protocol_counts` and `probe_error`.
  - (evidence schema 1.7.0) `pqc_probe_inconclusive_count`: advisory rows saying the scanning host's OpenSSL is too old to test for the hybrid post-quantum key exchange. The scorer does not read it. These rows are no longer counted in `pqc_hybrid_endpoint_count`, so they earn no agility credit and do not lift the no-post-quantum ceiling: the scanning host could not test the target, so nothing post-quantum was observed (`docs/report-interpretation.md` §3.4). `pqc_hybrid_endpoint_count` counts only real probe rows that confirmed a hybrid group.
  - (evidence schema 1.8.0, scoring 4.3) the two evidence ratios `agility_openapi_plaintext_ratio` and `agility_fuzz_crypto_posture_ratio` are gone, because the weights they fed are removed. `openapi_plaintext_server_count` now counts the distinct non-loopback plaintext servers declared by the spec, one per host and port, which equals the number of "API spec declares a plaintext HTTP server" findings. `fuzz_finding_count` stays as information only: nothing scores it.
  - (evidence schema 1.9.0, scoring 4.3) `adcs_not_assessed_count`: AD CS rows that assessed nothing, meaning error rows and the coverage-gap rows of a target whose AD CS container was reported absent or whose directory could not be read. They count as neither evidence nor scan errors for Identity Trust. A scan error row of AD CS or Kerberos is not identity evidence. A scan error row of S/MIME, DNSSEC or SAML is not counted by the identity counters, but it alone still makes Identity Trust assessed, so it scores 25 (ledger row 261228-identity-scan-error-rows-count-as-identity-evidence).
  - `finding_severity_counts` (every finding by severity) and `scored_finding_severity_counts` (the same counts without score-neutral configuration advisories, such as the JWKS verify-disabled finding; scoring, the roadmap and score-lift estimates read this one)
- `score`: readiness score output
  - `total`, `subscores`, `drivers` (a list of reason strings), `rating_cap_reason`, `domains_assessed`, `domains_total`, `score_divisor`, `computed_score`, `rollup_sum`, `coverage_disclosure`, `scoring_version`
  - `computed_score` is the score before any finding ceiling, and `rollup_sum` the numerator the report's rollup line prints, so `rollup_sum / score_divisor` rounds to `computed_score`. `rollup_sum` is not the sum of `subscores`: the endpoint domains set the level and each other assessed domain only subtracts its own shortfall (`docs/report-interpretation.md` §3.6). Both are `null` when no domain was assessed, and absent from files written before they were added.
  - From scoring 4.3 `score` and `roadmap` can carry `not_computed_reason` (a fixed text, "Score not computed: scoring failed on the server; see the server log."). It is `null` for a normal response. When it is set, `score.score`, the rating and every subscore are `null`, `confidence.confidence_score` can be `null` with rating `NO_DATA`, and the roadmap has no score lifts. A consumer must treat a `null` score as "not computed", never as 0.
  - `subscores` contains six entries: `hygiene`, `modern_tls`, `identity_trust`, `agility_signals`, `data_at_rest`, `data_in_motion` (each 0–25, or `null` for a domain that was not assessed)
- `confidence`: confidence output
  - `confidence` (a number), `confidence_factors` (an object with `coverage_ratio`, `scan_error_ratio`, `tls_enum_coverage_ratio`, `unknown_ratio`, `high_error_rate_ceiling`), `confidence_formula_version`
  - `high_error_rate_ceiling` holds `applied`, `threshold`, `ceiling`, `uncapped_score` and, from formula 2.2.0, `rate` and `rate_source` (`probe_error`, or `scan_error` when the evidence has no `probe_error`); see `docs/report-interpretation.md` §17. Formula 2.3.0 (5.30.1) keeps these keys and changes only what feeds `probe_error`; the evidence schema stays 1.6.0. Formula 2.4.0 keeps these keys too: `scan_error_ratio` now reads the narrower `scan_error` rate described above, and `tls_enum_coverage_ratio` and `coverage_ratio` leave out the post-quantum probe's extra TLS row; the evidence schema is 1.7.0
- `roadmap`: phased roadmap output (an object)
  - `roadmap_version`, `item_count`, `phase_counts`, `items`
- `calibration`: the scoring calibration in effect
  - `profile`, `overrides_applied`

## Data safety

- The intelligence JSON is summary-level: counts, ratios and scores, plus assessment metadata and roadmap and driver text derived from them (the roadmap is built from the evidence summary and the score, not from individual endpoints). `CryptoEndpoint` has no raw-certificate-PEM column, so no PEM can appear in it.
- Output is summary-level and deterministic for identical inputs (two runs over the same endpoints produce byte-identical content apart from the filename timestamp).

## TrendReport (Phase 31)

`compute_trend_report()` in `quirk/intelligence/trends.py` produces a session-over-session comparison between the two most recent distinct scan sessions. For `GET /api/trends`, a session is one scan run: rows are grouped by their `scan_run_id`, and each session is represented by its earliest `scanned_at` (`list_session_timestamps` in `quirk/intelligence/trends.py`, which the drift notifier also uses). Older rows that carry no `scan_run_id` are grouped by `scanned_at` truncated to the millisecond, so two such scans started within the same second remain distinct sessions. The endpoint `GET /api/trends` returns this schema.

### Wire format

Full two-session response (two or more distinct sessions in the database):

```json
{
  "current_session_ts": "2026-04-26T10:30:00+00:00",
  "previous_session_ts": "2026-04-26T09:00:00+00:00",
  "current_score": 84.0,
  "previous_score": 80.0,
  "score_delta": 4.0,
  "new_high": 0,
  "new_medium": 1,
  "new_low": 1,
  "resolved_high": 1,
  "resolved_medium": 0,
  "resolved_low": 0,
  "scan_errors_new_count": 0,
  "scan_errors_resolved_count": 1,
  "new_findings_sample": [
    { "host": "10.0.1.5", "port": 8443, "protocol": "TLS", "severity": "MEDIUM" },
    { "host": "10.0.1.7", "port": 22,   "protocol": "SSH", "severity": "LOW" }
  ],
  "resolved_findings_sample": [
    { "host": "10.0.1.3", "port": 443,  "protocol": "TLS", "severity": "HIGH" }
  ],
  "severity_transitions": [
    { "host": "10.0.1.9", "port": 443, "protocol": "TLS", "previous_severity": "HIGH", "current_severity": "MEDIUM" }
  ],
  "new_total": 2,
  "resolved_total": 1
}
```

**Added in 5.19.0 (Phase 178, IDENT-02):** `severity_transitions`, `new_total`, `resolved_total`.
Older clients that only read the severity-bucketed fields (`new_high`/`new_medium`/... and
`resolved_high`/`resolved_medium`/...) are unaffected — the three new fields are additive, with
backward-compatible defaults (`[]` / `0` / `0`) on the single-session response below.

| Field | Type | Added | Meaning |
|-------|------|-------|---------|
| `severity_transitions` | `SeverityTransitionResponse[]` | 5.19.0 | One entry per finding key (see "Match key" below; `(host, port, protocol)` in 5.19.0) present in both sessions whose severity changed. Each entry has `host`, `port`, `protocol`, `previous_severity`, `current_severity`, and from 5.29 `title`. An endpoint listed here is excluded from `new_findings_sample`/`resolved_findings_sample` — it did not appear or disappear, it changed. |
| `new_total` | `int` | 5.19.0 | Severity-agnostic count of newly appeared finding keys (`len(new_keys)`; `(host, port, protocol)` keys in 5.19.0, see "Match key"). Stays non-zero even when every row's severity is `NULL`, unlike the `new_high`/`new_medium`/`new_low` buckets. |
| `resolved_total` | `int` | 5.19.0 | Severity-agnostic count of finding keys present in the previous session but not the current one (`len(resolved_keys)`; `(host, port, protocol)` keys in 5.19.0). Same non-zero-even-without-severity guarantee as `new_total`. |

**Finding-level semantics (5.29, Phase 237, COUNT-02).** `new_total`, `resolved_total`, the severity buckets, the sample arrays and
`severity_transitions` now count derived findings (derived once per session with the Findings page's deriver), keyed by
`(host, port, canonical finding title)`. The `protocol` field on a sample or transition entry is nullable, and both gain an additive
`title` field. A severity change at an unchanged key is one transition; certificate-expiry day counts in a title are not churn.
From 5.30 (Phase 245, COUNT-08) the key also carries an optional instance; see "Match key" below.

### Single-session response (D-06)

When exactly one distinct session exists, `GET /api/trends` returns HTTP 200 with the following collapsed form (an empty database returns the same shape, with the timestamp and score fields null, every count zero and every array empty):

```json
{
  "current_session_ts": "2026-04-26T10:30:00+00:00",
  "previous_session_ts": null,
  "current_score": 84.0,
  "previous_score": null,
  "score_delta": null,
  "new_high": 0,
  "new_medium": 0,
  "new_low": 0,
  "resolved_high": 0,
  "resolved_medium": 0,
  "resolved_low": 0,
  "scan_errors_new_count": 0,
  "scan_errors_resolved_count": 0,
  "new_findings_sample": [],
  "resolved_findings_sample": [],
  "severity_transitions": [],
  "new_total": 0,
  "resolved_total": 0
}
```

`score_delta` is JSON `null`, NOT `0` — `null` signals "no comparison available", which the dashboard renders as the baseline empty state.

### Match key (D-03, re-keyed in Phase 178 / IDENT-02)

**Current key (5.30, Phase 245, COUNT-08):** `(host, port, canonical finding title, instance or "")`
(`quirk/intelligence/trends.py::finding_key`, the one index Trends, Compare and notify share).
`instance` is set only where one host, port and title can repeat: on each JWKS key finding (the
first 16 hex characters of a SHA-256 digest of the key material: key ID, key type, algorithm,
modulus or curve point, and size, but not the host or the JWKS location) and on each weak SAML
certificate finding that recorded a serial (the certificate serial). Every other finding has an
empty instance and keys as it did in 5.29. The instance is part of the key only; the sample and
transition entries do not carry it.

**History:** 5.19.0 keyed endpoint rows by `(host, port, protocol)`; 5.29 (Phase 237, COUNT-02)
keyed derived findings by `(host, port, canonical finding title)`; 5.30 added the instance. The
rest of this section describes the 5.19.0 change.

**As of 5.19.0**, findings are matched across sessions by the tuple `(host, port, protocol)` —
severity is NOT part of the match key. A finding is "new" if its key appears in the current
session but not the previous. A finding is "resolved" if its key appears in the previous session
but not the current. Severity is carried alongside the key (not embedded in it), so a severity
change at an unchanged `(host, port, protocol)` no longer surfaces as one resolved entry plus one
new entry — it surfaces as a single `severity_transitions` entry instead. See "Wire format" above
for the field.

**Why this changed:** severity is set only by some scanners and connectors (for example the AWS, Azure, GCP, database, Kubernetes and Vault connectors); TLS, SSH, container, email and source-code endpoints leave it NULL, so on a typical scan database the large majority of `crypto_endpoints` rows carry `severity IS NULL`. Before Phase 178
the match key included severity AND a filter dropped every `severity IS NULL` row before the
comparison ran, which together emptied both session's key sets whenever no row carried a severity — on such a
database (the typical case) every trend report showed 0 new / 0 resolved regardless of real change. The `severity IS NULL` filter was
removed and severity was moved out of the key so the delta reflects real endpoint-level movement;
see `docs/report-interpretation.md` §15 for the client-facing explanation.

### Severity buckets (D-05)

| ORM severity | Bucket  |
|--------------|---------|
| CRITICAL     | high    |
| HIGH         | high    |
| MEDIUM       | medium  |
| LOW          | low     |
| INFO         | excluded from the `*_high` / `*_medium` / `*_low` counts (still counted in `new_total` / `resolved_total`, and may appear in the sample arrays) |

### Excluded rows

- Rows with `scan_error IS NOT NULL` (D-04) — reported separately as `scan_errors_new_count` / `scan_errors_resolved_count`, NOT in the severity buckets. These two are a net change in the number of error rows, not a per-host match: `scan_errors_new_count` is `max(0, current errors - previous errors)` and `scan_errors_resolved_count` is `max(0, previous errors - current errors)`; rows whose `scan_error_category` is `missing_extra` are not counted (as of 5.29 `missing_binary` and `internal_target_refused` are advisory and not counted either, and from 5.30 `coverage_gap` and `privilege_fallback` too). As of 5.29 a connector outage row of the form "N of M targets ..." (`targets_unreachable`, `auth_failed`, `missing_credentials`, and from Phase 238 `unexpected_response`) counts M failed targets, so a full JWT, SAML or DNSSEC outage adds M; for database, Kubernetes and cloud connectors the forwarded in-band error rows also count, so a full outage may read up to 2M. Additionally, if a `(host, port)` pair has a scan_error in the current session, findings on that host and port are excluded from both sessions (as of 5.29; it was a `(host, port, protocol)` triplet in 5.19.0) to prevent phantom "resolved" findings for temporarily unreachable hosts.
- Rows with `scanned_at IS NULL` (D-13) — older data without a scan timestamp is ignored entirely; does not count toward session total.

### Sample arrays (D-08)

Sample arrays are capped at 5 entries. Sort order is severity descending (CRITICAL, HIGH, MEDIUM, LOW, then INFO and NULL severity) then host ascending then port ascending. Sample entries contain only `host`, `port`, `protocol` (nullable), `title`, and `severity` — no remediation text, no algorithm details.

## Trends Timeline (TREND-01)

A second endpoint `GET /api/trends/timeline` returns a multi-point sequence (not just a two-session diff), newest first, up to `n` points (default 30). It groups exactly like `/api/trends` (via `list_session_timestamps`): one point per scan run, so a scan whose stages stamped their rows at different times is still one point. Lives at `quirk/dashboard/api/routes/trends.py:get_trends_timeline`; response model is `TrendTimelineResponse` in `quirk/dashboard/api/schemas.py`.

`/timeline` is a separate endpoint and does not change the `/api/trends` response described above.
