# QU.I.R.K. — Operator's Guide

*(Audience: enterprise administrators deploying and operating QU.I.R.K. on customer
estates. This is the single canonical entry point — read top-to-bottom for a deployment
walkthrough or jump to the section you need. Each section is short by design and links
to a deeper doc where one exists.)*

QU.I.R.K. is dashboard-first and CLI-complete. Start a scan from the dashboard's **New Scan**
page, or run it from the command line against a config file. Both paths run the same scanner:
the dashboard writes a per-job config and launches `run_scan.py` with it. The CLI is the
supported route for automation, sensors and repeat engagements. This guide covers both; §3
starts with the dashboard.

**Prerequisites:**
- Python 3.10 to 3.14 (CI tests 3.11)
- macOS / Linux host with outbound network reach to scan targets
- (Optional) Docker for the chaos lab smoke test

---

## 1. Install

QU.I.R.K. installs from PyPI as `quirk-scanner`. (The PyPI project named `quirk` is an
unrelated package; do not install it.) Use `pip install quirk-scanner` for the core scanner
(TLS, SSH, JWT, Discovery, Fingerprint), or `pip install 'quirk-scanner[all]'` for a one-shot
install of the optional bundles that are safe to combine. Quote the extras: zsh, the macOS
default shell, treats `[...]` as a glob and fails with `no matches found`. `[all]` leaves out
four extras: `[identity]` (Kerberos), `[hw]` (SNMP, Modbus and BACnet hardware scanning),
`[api]` (OpenAPI spec validation and the active REST fuzzer) and `[dev]` (build tooling).
`[identity]` is excluded because `impacket` depends on `pyOpenSSL`, whose own `cryptography`
requirement can make pip downgrade the `cryptography` package the TLS scanner relies on
(Phase 45-01 D-07). Install `pip install 'quirk-scanner[identity]'` separately, into its own
environment, if you need Kerberos coverage. SAML and DNSSEC need no extra: they run on `lxml`
and `dnspython`, which are core dependencies.

> See also: [`docs/installation.md`](installation.md) for full install reference,
> system requirements, and OS package prerequisites.

---

## 2. Configure

The CLI takes its settings from a YAML config file passed with `--config <path>`. It does not
read `./config.yaml` on its own: bare `quirk` on a terminal opens the dashboard instead (with no
terminal it prints usage and exits 2), and the guided terminal setup is `quirk wizard`. The dashboard's New Scan page does not build the scan from that file; it generates
a per-job config from the form (§3.1.2 previews it) and launches the scanner with it. Only the
`security.allow_internal_targets` and `security.trusted_targets` policy keys are read from the
server's own config file (`QUIRK_CONFIG_PATH`, default `./config.yaml`). A config file must
contain the `assessment`, `scan` and `output` blocks; `targets`, `connectors`, `intelligence`,
`security`, `report`, `broker_credentials` and `remediation_aliases` are optional. Some
`connectors.enable_*` flags need an optional extra. Enabling one whose extra is missing does
**not** fail the run. Most such connectors (for example Kerberos, database, GCP/Kubernetes/Vault,
AD CS, S/MIME, email and broker) then emit a `missing_extra` advisory finding (Phase 45
INSTALL-02). The advisory is per scanner: a missing Google client library advises only GCP,
a missing `kubernetes` SDK only Kubernetes and a missing `hvac` only Vault. Database
advisories are per driver (PostgreSQL `psycopg2`, MySQL `PyMySQL`) and appear only when that
engine has targets configured and its driver is absent. The `[hw]` connectors (SNMP, Modbus
and BACnet) emit an advisory too, when their `enable_*` flag is on and the module is absent:
it says to run `pip install 'quirk-scanner[hw]'`. The dashboard's New Scan page shows the same
install hint beside the SNMP, Modbus and BACnet toggles when the server lacks the module.

A command line that has options but no `--config` (`quirk --quiet`, `--verbose`, `--profile`,
`--targets-file`) still goes to the guided setup on a terminal; with no terminal it prints usage and
exits 2.

### 2.0 What a stock install scans out of the box (v5.19 — Phase 184.2)

Running `quirk init` then `quirk --config config.yaml` with no further edits scans more than
"nothing" — five connectors ship **armed but inert**, two ship **actively scanning**, and
everything else ships **off with a stated reason**:

- **Five target-guarded connectors are armed but inert:** `enable_jwt`, `enable_container`,
  `enable_source`, `enable_dnssec`, `enable_saml` all ship `true`, but each short-circuits on an
  empty target list — they do nothing until you populate `jwt_targets`, `container_targets`,
  `source_targets`, `dnssec_targets`, or `saml_targets` respectively.
- **Email and broker connectors (`enable_email`, `enable_broker`) are on, and unlike the five
  above they are NOT inert.** Broker probes every host on which port fingerprinting found a TLS candidate port or any other open port (Phase 277), so a scan contacts the broker default ports on more hosts than before, and names the target hosts it did not probe in an INFO notice. Email probes those hosts plus every target host with any open scanned port (Phase 265), and names the target hosts it did not probe in an INFO notice. Each is skipped as `no-eligible-targets` when there is no such host. Email has no
  dedicated target list; broker now does — **`connectors.broker_targets`** (Phase 190, TRIAGE-06)
  lets you name explicit `host`/`host:port` entries that are probed *in addition to* each broker
  family's hardcoded default ports (`broker_azure_namespaces`/`broker_sqs_regions` similarly
  *add* cloud-broker probes rather than narrowing the host sweep). See
  [`docs/configuration.md`](configuration.md) § "`connectors.broker_targets` — explicit broker
  ports" for syntax and the ADDITIVE-semantics guarantee. This was already true before this
  phase for the base `enable_email`/`enable_broker` toggles: the `standard` profile (the CLI
  default) auto-enables both whenever they are unset, and an explicit `false` has always been
  respected via the `_user_set_fields` mechanism (Phase 72 D-02/WR-11).
- **Everything else ships `false`**, each with an inline reason: credentials required (AWS,
  Azure, GCP, database, S3, Blob, Kubernetes, Vault), an optional extras package required
  (Kerberos, S/MIME, AD CS, SNMP), the connector probes live OT/ICS equipment and needs
  explicit opt-in (Modbus, BACnet), or the key is not a scanner toggle at all (`enable_nmap`, `enable_codesign`, `enable_authenticated_mode`, `enable_recurring_otics`; each is driven by a CLI flag or the scheduler).
- **The default TLS port list widened from 3 ports to 17** — `scan.ports_tls` now matches the
  same `CONSULTING_TLS_PORTS` set the CLI wizard and the dashboard's "Common TLS ports" scope
  already used. This means a stock scan now also TLS-probes ports commonly used by PostgreSQL,
  MySQL, and Vault (5432, 3306, 8200) — at the TLS layer only, independent of whether the
  credentialed `db`/`vault` connectors are enabled.
- **Plaintext-HTTP classification no longer follows `scan.ports_tls` (Phase 186, TRIAGE-176-02).**
  Previously, any plaintext-HTTP finding on a port in `scan.ports_tls` was relabelled `"HTTP on
  TLS-designated port"` — this made every scanned-but-plaintext port look like a TLS
  misconfiguration. Findings are now relabelled only for the well-known TLS port set (443, 8443,
  9443, 10443, 4433, 5001) or ports you explicitly list in the new `scan.tls_designated_ports`
  option. If you relied on the old behavior to flag plaintext HTTP on a non-standard TLS port
  (e.g. 8444), add it to `scan.tls_designated_ports` to preserve that reporting. See
  [`docs/configuration.md`](configuration.md) § "TLS-designated ports override" for details.

**To narrow the out-of-the-box posture for an engagement:** edit `connectors.enable_email` /
`enable_broker` to `false` if you don't want those probed, and edit `scan.ports_tls` directly to
shrink the port list. See [`docs/configuration.md`](configuration.md) § "Connectors Block" for
the full 25-key disposition table (which flag means what, and why it ships the value it does) and
§ "Default TLS port list" for the complete 17-port list.

### 2.1 Generate a starter config — `quirk init`

Run `quirk init` to scaffold a starter `config.yaml` in the current directory. The
command copies `quirk/config_template.yaml` and is the recommended starting point for
new deployments. Edit the generated file to set assessment metadata, target lists, and
connector enable flags before your first scan.

```bash
quirk init                  # writes ./config.yaml
quirk --config config.yaml  # use the generated config
```

### 2.2 Optional extras matrix

| Extra | Adds | Typical use |
|-------|------|-------------|
| `quirk-scanner[dashboard]` | FastAPI server + Playwright PDF rendering | Local web dashboard, PDF reports |
| `quirk-scanner[identity]` | impacket, ldap3 | Kerberos scanner (install separately — not in `[all]`). SAML / DNSSEC need no extra: `lxml` and `dnspython` are core dependencies. **Interacts with the core `sslyze` dependency:** the sslyze 6.x line (the one Python 3.10 gets, 6.3.1) caps `cryptography<47`; the sslyze 7.x line (Python 3.11+) caps it `<51`. On Python 3.11+ a *clean* install resolves sslyze 7, cryptography 50.0.2 and pyOpenSSL 26.5.1, which accept each other; on Python 3.10, `pip install -e ".[all,identity]"` resolves sslyze 6.3.1, cryptography 46.0.7 and pyOpenSSL 26.2.0, which also accept each other. An *incremental* `pip install sslyze` on the 6.x line into an environment already holding a newer pyOpenSSL (26.4.0 requires `cryptography>=49`) downgrades cryptography and leaves pyOpenSSL unsatisfied, because pip's resolver does not reconsider already-installed distributions. If you see that warning, re-run the full install command to re-resolve the environment and confirm with `pip check`. QUIRK imports pyOpenSSL nowhere, so only impacket-backed Kerberos scanning is affected in the meantime. |
| `quirk-scanner[adcs]` | ldap3 | AD CS and S/MIME scanners (in `[all]`) |
| `quirk-scanner[cloud]` | google-api-python-client, google-auth, azure-mgmt-storage, kubernetes, google-cloud-container, azure-mgmt-containerservice, hvac | GCP, Azure Blob/AKS, Kubernetes and HashiCorp Vault connectors |
| `quirk-scanner[db]` | psycopg2-binary, PyMySQL | Postgres / MySQL TLS-mode scanning (RDS encryption is part of the AWS connector) |
| `quirk-scanner[motion]` | redis, kafka-python (via `[broker]` + `[kafka]`) | Broker scanner (Kafka / Redis). The email scanner and all broker **TLS** probing need no extra — `sslyze` is a core dependency since 5.25.0; earlier releases left it undeclared. |
| `quirk-scanner[hw]` | pysnmp, sysdescrparser, pymodbus, bacpypes3 | SNMP, Modbus and BACnet hardware scanning (not in `[all]`) |
| `quirk-scanner[api]` | openapi-spec-validator, schemathesis | OpenAPI spec scanning and the active REST fuzzer (not in `[all]`) |
| `quirk-scanner[docx]` | python-docx | DOCX report (in `[all]`) |
| `quirk-scanner[notify]` | slack-sdk | Slack notification channel (in `[all]`) |
| `quirk-scanner[tickets]` | jira | Jira ticketing (in `[all]`) |
| `quirk-scanner[all]` | `[dashboard]`, `[cloud]`, `[db]`, `[motion]`, `[adcs]`, `[docx]`, `[notify]`, `[tickets]`, `[cbom]` and `[redis]` | One-shot enterprise install; **excludes** `[identity]`, `[hw]`, `[api]` and `[dev]` |

### 2.3 Vertical editions (v5.6+)

The dashboard can run as an industry-specific edition (currently `general` or
`healthcare`). Set `QUIRK_VERTICAL=healthcare` in the server environment, or add a
top-level `vertical: healthcare` key to the YAML file `QUIRK_CONFIG_PATH` points at (default `./config.yaml`).
The env var wins; unknown values fall back silently to `general`. Verify the active
edition after startup with `curl http://127.0.0.1:8512/api/config` (unauthenticated,
returns `{"vertical": "..."}`).

The healthcare edition adds a "Healthcare Posture" page, sidebar badge, and an
EHR/PACS/portal scan preset; general installs are unchanged. See
[`docs/configuration.md`](configuration.md) § Vertical Editions for the full reference.

> See also: [`docs/configuration.md`](configuration.md) for the full reference of every
> config block and flag, [`docs/sample-config.yaml`](sample-config.yaml) for an
> annotated example.

### 2.4 Dashboard security tail (first released in 5.11.0 — Phase 143)

Three small operator-facing additions shipped in Phase 143:

- **Scan-date badge** — every page that has the dashboard sidebar (all except the sign-in screen
  and the `/print` export page) shows a persistent "Latest scan: {date} {time}" (or "No scan yet")
  badge in the sidebar. When you pick an older scan in the scan selector it reads "Viewing scan:
  {date} {time}" instead, and "Scan list could not be loaded" in red if the list failed to load.
  It refreshes on each page change and when a scan finishes (it does not poll), so it tells you
  which scan you are looking at. "No scan yet" appears only when the list loaded and holds no
  complete scan. If a later refresh fails, the red line is shown above the date the badge already
  had, which stays. While the list is being refetched to find a scan that just finished, it reads
  "Viewing scan: loading date". See [`docs/report-interpretation.md`](report-interpretation.md) §11.
- **`security.trusted_targets` scan-consent allowlist** — an opt-in list of exact hosts/IPs and
  CIDR ranges QUIRK is authorized to scan. Empty/absent = allow-all (backward compatible). The
  two entry points check the same inputs. The CLI checks the config's `targets.fqdns`,
  `targets.cidrs`, `targets.include_ips` and every host-naming `connectors.*` field (checked
  whether or not that connector is enabled, and the explicit registry host of a container image
  reference). The dashboard's "New Scan" page checks the form targets and the Connectors-panel
  hosts against the server config's list, and writes that list into the job config so the scan
  enforces it too; an unreadable server config refuses the job with `QRK-DASHBOARD-014`. A connector target
  value with no readable host is refused while `trusted_targets` is set, and an IP literal containing
  non-ASCII characters is refused with its own message. A connector target value that does not read as exactly one host and port is refused while
  `trusted_targets` is set, and the AD CS, S/MIME, code-signing, PostgreSQL and MySQL connectors skip such a
  value; kubeconfig cluster servers and explicit image registries are held to the same rule, and URL target fields take `http` and `https` URLs; a `trusted_targets` entry that is not a string refuses every target until it is fixed, and the CLI
  exits 2 on a trust-gate refusal. The AD CS, S/MIME and code-signing connectors
  follow no LDAP referral, so a directory cannot redirect them to a host the trusted-targets check did
  not see. See
  [`docs/configuration.md`](configuration.md) § `security.trusted_targets`.
- **Windows Authenticode signing (build mechanism, not yet activated)** — the
  `windows-package` release CI job now contains the wiring to Authenticode-sign the Windows
  sensor `.exe` via `signtool.exe`, gated cleanly on the presence of
  `QUIRK_SIGNING_CERT_BASE64`/`QUIRK_SIGNING_CERT_PASSWORD` repo secrets. **No real signing
  certificate exists yet** — until one is provisioned and those secrets are added, released
  Windows binaries remain unsigned (the release notes' "UNSIGNED BINARY NOTICE" is accurate and
  unchanged). The signing step activates automatically, with no code changes, the moment a real
  certificate secret is configured; the release notes' unsigned-binary notice is static text and
  would then need editing.

On a short browser window the sidebar's link list scrolls. A fade at its bottom edge means more links
are below; it disappears once you reach the last link.

### 2.4.1 `GET /api/config/effective` — auth-gated, unlike `GET /api/config` (PARITY-01, Phase 192)

The dashboard's pre-existing `GET /api/config` endpoint returns only the active vertical and does
not require the dashboard API token. The new `GET /api/config/effective` endpoint — added for the
New Scan page's Effective config panel (§3.1.2) — **does require the dashboard API token** when
`QUIRK_API_TOKEN` (or `security.api_token` in the server's config) is set, because it accepts caller-supplied form parameters (targets, profile,
etc.). A `security.api_token` is read from the server's config file even when the file holds only a
`security:` section. The endpoint returns the merged, redacted
config those parameters would produce, with two differences from the job a submission writes: its
`output.directory` is a temporary path rather than `output/jobs/<job id>`, and credential values never
reach it. It shows the server config's own `security.allow_internal_targets`, the value a real job takes. The preview receives credentials by name only: the New Scan page sends only the names of the credential fields you have filled, and the
response marks each as `set` or `not set`.
Treat it as an
authenticated preview endpoint, not a public config-read endpoint. Credential fields in its
response are always redacted to `•••• (set)` / `•••• (not set)` regardless of caller — there is no
authenticated mode that returns real credential values.

---

## 3. Scan

There are three ways to start a scan: the dashboard's **New Scan** page (§3.0), the
guided CLI setup (`quirk wizard`), and the CLI against a pre-authored config file (§3.0.1). All three run
the same scanner.

### 3.0 Start a scan from the dashboard

**Before a client scan**

Run this checklist before pointing a dashboard scan at a client environment. A connector that
cannot run is recorded as skipped or failed with a reason (§3.1.3); it is never silently green.

1. **Server policy for internal targets.** The server reads a `config.yaml` (`QUIRK_CONFIG_PATH`,
   or `./config.yaml` in the directory `quirk serve` was started in). Set
   `security.allow_internal_targets: true` there if the engagement includes internal IdPs or
   APIs (for example an IdP at `sso.corp.internal` on a `10.x` address), and scope
   `security.trusted_targets` to the engagement's hosts. Treat the flag as server policy for this
   engagement, never a blanket default: the New Scan form cannot set it (a token holder can set it on
   the Server Settings page, §3.1.10, which asks for confirmation), and only the JWT, SAML, OpenAPI
   and REST fuzz scanners apply the guard (TLS and SSH scans are unaffected). Without it those
   connectors read `skipped` / `internal-target-refused`.
2. **Credentials in the server's shell.** Start `quirk serve` in a shell that already holds the
   cloud credentials it should use (for example after a fresh `aws sso login`), because dashboard
   jobs inherit the server's environment. Under an expired SSO session the cloud phase reads
   `skipped` / `missing-credentials`, or `auth-failed` if the service rejected the credential.
3. **Zero results are unverified.** Treat any enabled connector with zero results as unverified
   until Scan Coverage (§3.1.3) shows that it `ran`. A database that fails to connect shows a
   failed row (a red Failed badge) on Data at Rest, and the phase reads `failed` (or
   `auth-failed`) when no target answered. A Postgres server that answered but whose scanner role
   lacks `pg_read_all_stats` shows a neutral Incomplete row with the `GRANT` remediation instead.
   An empty state that says "Failed: the scanner stopped with an error" means the phase itself
   raised; look at the scanner, not the network.

**New Scan warning.** When a JWT or SAML connector URL field holds a value the server policy
would refuse, the New Scan form shows a non-blocking notice (`role="status"`) above Run Scan.
Those two lists are the only form values `security.allow_internal_targets` gates, so plain
Targets (TLS and SSH) are never checked. The notice lists each refused value with its field and
reason, says those targets will not be scanned, names `security.allow_internal_targets` in the
server's `config.yaml` as the policy, and states that TLS and SSH scanning are unaffected. When
the check could not cover every value it says so. When the server's `config.yaml` cannot be read
it says scans will be refused until it is fixed (`POST /api/jobs` answers 503 DASHBOARD-014). Run
Scan stays enabled. The form fills it from the auth-gated, CSRF-protected, read-only
`POST /api/config/internal-target-check` (JSON body `{"connectors": {"jwt_targets": [...],
"saml_targets": [...]}}`, with the `X-Quirk-Request: 1` header), which answers
`{allow_internal_targets, config_error, internal: [{field, preview, reason}], truncated}`. It only
resolves names (DNS, never a connection): previews are redacted, at most 32 values and 16
hostnames are checked, lookups stop after 3 seconds, and a half-typed hostname is not resolved.
There is no `docs/api-reference.md` yet, so this endpoint is documented here.

1. Start the dashboard with `quirk serve`. It listens on `127.0.0.1:8512`, and it refuses a
   non-loopback `--host` unless a dashboard token is set or `--insecure` is passed. Open
   `http://127.0.0.1:8512` in a browser.
2. Click **New Scan** in the sidebar (route `/scan/new`).
3. Fill in the form, top to bottom: **Targets** (a hostname, IP address, CIDR range or a
   comma-separated list; a newline-separated list is rejected), **Scan Profile** (Quick,
   Standard or Deep), **Calibration** (Strict, Balanced or Lenient), **Port Scope** (Top 1000
   ports, Common TLS ports, All ports or Custom) and the **Enable nmap discovery** checkbox
   (forced on for Top 1000 and All ports). The **Targets** block also has **Additional IPs** and
   **Exclude** fields (see "More New Scan fields" below). When the active vertical edition has a preset
   (§2.3), an **Apply** button fills the form from it. The collapsed **Connectors** (§3.1.4),
   **Advanced** (§3.1.5) and **Effective config** (§3.1.2) panels sit between these options
   and the button.
4. Click **Run Scan**. The dashboard validates the targets, starts the scan in the background
   and opens the job page (`/scan/job/<job id>`), which shows progress and, once the scan has
   completed, its Scan Coverage chips (§3.1.3). A dashboard-started scan writes its config, log
   and reports under `output/jobs/<job id>/`, relative to the directory `quirk serve` was started
   in. The Executive page's download buttons (§3.1.7) follow the scan selected on that page, and the
   **Reports** button on each Scan History row (§3.1.7) lists that scan's files, so a
   dashboard-started scan's reports can be downloaded from the dashboard.

**More New Scan fields (Phase 250).** Everything below is optional; an untouched form sends today's
request body, and a blank field keeps the default or the server's `config.yaml` value.

- **Additional IPs** (`include_ips`): extra hosts to scan beyond the targets. Single IP addresses or
  hostnames only, comma or newline separated. A CIDR range is refused with a message that points you at
  Targets. Each host passes the same trusted-targets check as Targets.
- **Exclude** (`exclude_ips`): hosts to skip. IPs, CIDR ranges and hostnames are all accepted, with the
  same matching the CLI's `targets.exclude_ips` uses. An entry containing `/` that is not a valid network
  is refused.
- **Report details** (a collapsed panel; a "Set" badge shows on it when any field is filled): **Assessment
  Name**, **Report Owner**, **Time Zone** (an IANA name such as `Europe/London`, validated), **Data
  Classification** (moved here from the Advanced panel) and **Crown Jewels** (comma or newline separated; they
  get the accent ring on the Exposure Map, see `docs/report-interpretation.md`). Control characters are
  stripped, each text field is capped at 200 characters, and crown jewels are capped at 256 entries.
  Blank fields keep the config defaults.
- **OpenAPI Spec** (in the Advanced panel): **No spec**, **Upload a file** (JSON or YAML, up to 5 MiB) or
  **Use a URL**. The browser never names a path on the server: an upload is stored with the job and the
  server derives the path. A URL must pass the server's target policy and its host must be one of the
  scan's targets. An uploaded YAML spec may not use aliases (expand them or upload JSON). Details and refusal
  rules are in `docs/configuration.md` ("OpenAPI Spec Analysis").
- **Remembered port scope.** The page remembers the last Port Scope and custom port list in this browser
  only (`localStorage` key `quirk.newScan.portScope`), saved after a scan is accepted, and shows "Restored
  from your last scan." when it applies a non-default value. It is per browser and never sent to the
  server. A Clone takes precedence over the remembered value.
- **Clone.** On the scan history page, **Clone** opens New Scan with the whole configuration of that scan
  restored: targets, profile, calibration, nmap checkbox, port scope and custom ports, connector toggles and
  detail fields, Advanced fields, Additional IPs, Exclude, Report details and an OpenAPI URL. It reads
  `GET /api/jobs/<id>/config`, which is authenticated and redacted. **Credentials are not copied** (a
  notice says so, and any `user:pass@` inside a URL is dropped from the form; re-enter them under Connectors), and an **uploaded OpenAPI spec is not copied** (upload it
  again). The server's own block (the Server Settings values) is never put into the form. If the job's
  stored configuration cannot be read, the form falls back to the targets, profile and calibration from the
  history row and says so.

### 3.0.1 Start a scan from the CLI

Run `quirk --config config.yaml` to run non-interactively against a pre-authored config
(recommended for CI and customer engagements), or `quirk wizard` for the guided terminal setup.
Bare `quirk` is not the wizard: on a terminal it starts the dashboard (the same defaults as
`quirk serve`) and prints `No command given, so starting the dashboard. For the guided terminal
setup, run: quirk wizard`; with no terminal attached (a pipe, cron, CI) it prints usage to stderr
and exits 2 without running anything. The refusal is not limited to bare `quirk`: any invocation
without `--config` that would reach the guided setup, including `quirk --quiet`, `quirk --verbose`,
`quirk --profile quick` and `quirk --targets-file FILE`, prints `No --config given and no terminal
attached, so nothing was run.` plus usage to stderr and exits 2 when there is no terminal (a missing
or closed stdin counts as no terminal). On a terminal those invocations are unchanged. If the
`[dashboard]` extra is not installed (bare `quirk` checks for both `uvicorn` and `fastapi`), bare `quirk`
prints INSTALL-002 followed by `Or run quirk wizard for the guided terminal setup.` and exits 1.

`quirk wizard` needs a terminal; without one it prints `quirk wizard needs a terminal. Use quirk
--config FILE to run a scan without one.` and exits 2. `quirk wizard --help` works without a
terminal. The wizard takes no scan arguments: `quirk wizard --config FILE` (or any other option)
is rejected with exit 2, so use `quirk --config FILE` for unattended runs. Targets accept a comma-separated list,
`@filepath` indirection (the file must sit under the current directory),
`--targets-file <path>`, and CIDR ranges (Phase 47). `--targets-file` replaces `targets.fqdns` and
`targets.cidrs` from the config (it does not merge); `targets.include_ips`, `targets.exclude_ips`
and connector target lists are kept.
Outputs land in `output.directory` (`./quirk-output` in the starter config): an HTML report, a
DOCX report, a PDF (when Playwright's Chromium is installed), `executive-summary-<ts>.md`,
`technical-findings-<ts>.md`, `scorecard-<ts>.md`, `roadmap-<ts>.md`, `findings-<ts>.json`,
`intelligence-<ts>.json`, `run-stats-<ts>.json`, and the CycloneDX CBOM as both
`cbom-<ts>.cdx.json` and `cbom-<ts>.cdx.xml`. The SQLite database is `output.db_path`. A CLI scan (`quirk --config <file>.yaml`) uses the same phase recorder as the dashboard, so the same
Scan Coverage reasons (§3.1.3) appear for CLI runs.

### 3.1 Interpreting Results

Findings carry a severity and, where the finding title joins `COMPLIANCE_MAP`, control
references from PCI-DSS, HIPAA, FIPS 140-3, SOC 2 and ISO 27001; the dashboard classifies each
endpoint's quantum safety as Safe, At Risk, Vulnerable or Unknown. The CBOM lists the
cryptographic assets the scan discovered.

> See also: [`docs/getting-started.md`](getting-started.md) for a zero-to-first-scan
> walkthrough, [`docs/report-interpretation.md`](report-interpretation.md) for
> plain-English finding/score explanations and client-conversation guidance.

### 3.1.1 Reading domain coverage in the headline score (SCORE-06, Phase 188)

As of scoring v2, the headline Quantum-Readiness Score is computed only from the domains a scan
actually assessed — an unassessed domain is excluded, never fabricated as a full 25/25 (see
[`docs/report-interpretation.md`](report-interpretation.md#36-coverage-exclude-and-rescale-and-the-not-computed-state-phase-188-score-06)
for the reader-facing explanation). The three endpoint domains set the level and each other
assessed domain can only subtract its own shortfall, so a domain assessed for the first time does
not raise the score when it is clean. Operators should know how to tell which domains were
unassessed and what to do about it:

- **Where to look.** Every report surface — CLI markdown, HTML, DOCX, the dashboard executive
  page, and `intelligence-{stamp}.json` — prints a `"N of 6 domains assessed"` disclosure next to
  the score. On the dashboard, an unassessed subscore renders as an em-dash (`—`) in place of its
  gauge rather than a `0`. A scan with zero assessed domains shows an explicit "Readiness score not
  computed" statement instead of a score.
- **What to scan to raise coverage.** The six domains are `hygiene`, `modern_tls`,
  `identity_trust`, `agility_signals`, `data_at_rest`, and `data_in_motion`. `hygiene`,
  `modern_tls` and `agility_signals` are assessed whenever the scan finds at least one assessable
  endpoint; `identity_trust` also needs an observed certificate or a Kerberos, SAML, DNSSEC,
  S/MIME or AD CS endpoint (a Kerberos endpoint counts only when it returned encryption types; see
  the Kerberos scanner section). The two domains most often left unassessed are:
  - `data_at_rest` — needs a database, RDS, S3, Azure Blob, Kubernetes or Vault connector
    scanner (§6) enabled and reachable.
  - `data_in_motion` — needs the email or broker scanners (§6.2) enabled and reachable.
  If a report consistently shows fewer than 6 of 6 domains assessed, check `connectors:` in your
  config for these scanners before treating the score as final.
- **Scores are not comparable across scoring versions.** A lower number after a scoring-version
  upgrade may simply reflect honest exclusion of previously-fabricated points, not a regression —
  do not compare trend lines across a scoring-version boundary. See `CHANGELOG.md`'s 5.25.0
  entry for the v3 migration decision record. The current scoring version is 4.0.
- **Scoring v4 (Phase 234) counts weaknesses instead of taking their share of the scan.** Each
  weakness costs `weight × min(1, count / 40) ^ 0.5`, where `count` is the number of endpoints or
  certificates that carry it, so adding only healthy endpoints in domains that are already assessed
  no longer raises the score (under v3 a deeper scan of the same estate could raise it). Scan
  errors are counted the same way. Every classical certificate key (RSA, ECDSA or EdDSA) costs the
  same −8 agility penalty, and only a post-quantum key exchange or certificate key earns agility
  credit. The project's calibration estates keep their v3 scores (100, 78, 46, 24 and 18). On a
  real 370-endpoint scan from 2026-09-14 the dashboard's score moves from 17 (computed 69) under v3
  to 18 (computed 71) under v4. Small estates score somewhat higher than under v3, and estates whose
  score was propped up by many healthy endpoints score lower. The first clean result in a domain
  that was not assessed before can still raise the score, because that domain joins the average.
  The Phase 234 code review corrected three v4 rules before release, without moving any of the
  numbers above: the +6 mTLS credit is granted once, when any service requires mutual TLS, not per
  mTLS service; the "certificate key types undetermined" −8 applies even when other certificates
  are post-quantum; and a Kerberos result that records an error is not identity evidence. The
  scoring version stays 4.0. See `docs/report-interpretation.md` §3 and §3.6.
- **Scoring v3 (5.25.0) lowered scores substantially, by design.** Expect a large drop on estates carrying
  open CRITICAL/HIGH findings, and a cap at the top of GOOD on any estate with no observed hybrid
  post-quantum key exchange. Two changes drive it: consequence is now **absolute** rather than
  proportional (a high count of CRITICAL/HIGH findings sets a ceiling irrespective of estate size),
  and "no PQC, no 100" is enforced on a quantum-readiness product. On the project's 31-host
  reference estate the score moved 87 → 18. Whenever a ceiling binds, the score carries a reason
  naming the finding set that capped it and the uncapped figure, so a capped number is never
  mistaken for a computed one.

### 3.1.2 Previewing what a scan will run with — the Effective config panel (PARITY-01, Phase 192)

The New Scan page in the dashboard has a collapsed "Effective config" panel above the Run Scan
button. Expanding it fetches `GET /api/config/effective` with your current form selections
(targets, profile, calibration, nmap toggle, port scope, custom ports, vertical, and any Connectors
or Advanced fields you touched) and previews the **config that submission would run with**, apart
from the output directory §2.4.1 lists — not the server's base config file, and not a static default. It re-fetches automatically as you
change form fields while the panel stays open, and never fetches at all if you leave it collapsed.

Two tabs render the same server response two ways:

- **Grouped** (default) — one table per config section (Targets, Scan, Connectors, Output,
  Assessment, Intelligence, Security), one row per field, with a provenance badge: "Overridden"
  (the job config the form generates sets the value, rather than the built-in default) or
  "Preset: {profile}" (the scan profile's preset applied it, for example "Preset: standard"); a
  field with neither badge is a plain default.
- **Raw JSON** — the identical redacted payload, rendered as indented JSON text under the "Raw
  JSON" tab label (JSON is valid YAML, so the text can be pasted into a config file), for
  operators who want to copy the exact config.

**Credentials never leave the server.** Any credential-bearing field (e.g. `connectors.vault_token`,
`security.api_token`) renders only the literal placeholder text `•••• (set)` or `•••• (not set)` —
never a real value, in either tab, and never inside an editable input. If you ever see a real
credential value in the Raw JSON tab, that is a redaction bypass and should be reported
immediately.

The preview shows `•••• (set)` for a credential field you have filled in on the New Scan form, even
though the form's value never leaves the browser through this panel: the page sends only the
field names, not the values, and the server marks each named credential as set. A field you have
left empty shows the server's own state (its config file or environment).

A failed fetch renders an "Effective config unavailable" notice without blocking scan submission —
the panel is advisory-only and never gates the Run Scan button. If the server's own config file
cannot be read, the preview answers 503 (`DASHBOARD-014`) and shows this notice, and a submission
is refused with the same code until the file is fixed.

### 3.1.3 Scan Coverage chips (OBS-02, Phase 192)

Both the scan-job page (once the job has completed) and the scan-history page (per past
scan, via the row's expand chevron) show a "Scan Coverage" chip pair: `{N} ran` (green) /
`{M} skipped` (neutral outline), reading through `GET /api/scans/{scan_run_id}/coverage` (or the
`GET /api/jobs/{job_id}/coverage` convenience wrapper that resolves a job's scan run). Both endpoints
require the dashboard API token like every other `/api/scans`/`/api/jobs` route.

Expanding "Show detail" reveals one row per scanner phase — ran rows show duration, skipped rows
show the reason and detail exactly as described in `docs/report-interpretation.md` §22's skip-reason
table, colored by severity (`ran` green; `missing-credentials`, `missing-binary`,
`internal-target-refused`, `auth-failed`, (5.29) `unexpected-response`, (5.30) `scanner-error` and (Phase 247) `invalid-config` in the high-severity orange; `failed` red; the other
three skip reasons `disabled-by-config`, `missing-extra` and `no-eligible-targets` neutral).
`internal-target-refused` means every target of that connector is an internal address that server
policy refuses (§3.0 checklist); `auth-failed` means every target answered but rejected the
credentials (for example an expired SSO session or a rejected Vault token); `unexpected-response`
(5.29) means every SAML or JWT target that answered sent something other than the expected document
(§3.1.9); `scanner-error` (5.30) means QUIRK's own probe library failed on every target (an sslyze
internal error on each explicit broker target), which says nothing about the target; `invalid-config` (Phase 247) means every entry of the connector was refused as invalid configuration before any probe (fix the named entry; it adds no outage to Trends). A connector reads `ran`
only if at least one target answered, and a source scan where every target fails reads `failed`,
not `skipped`, as in 5.28.1. Dashboard pages with no data for a domain state the recorded reason
instead of a generic empty line, and Data at Rest lists a database target that failed to connect as
a failed row. `missing-binary` (5.28.1) means a
configured container scan (or source scan) could not run because its required external
binary is not on `PATH`:
the domain reads Not assessed and one `missing_binary` advisory row is recorded. Like every
other skip reason it is not a scan error, so it does not lower the readiness score.

**Scans from before this feature (pre-v5.21)** show an honest two-line notice — "Coverage data not
recorded" / "This scan predates per-phase coverage tracking (pre-v5.21). Re-scan to get full
coverage detail." — never a fabricated `0 ran / 0 skipped` pair. There is no backfill; the only
way to get coverage data for an older scan is to re-scan it.

### 3.1.4 Connectors panel — enabling connectors and supplying credentials from the dashboard (PARITY-02/PARITY-03, Phase 193; PARITY-05/PARITY-06, Phase 197)

The New Scan page carries a "Connectors" panel above the Effective config panel (§3.1.2). Expanding
it (lazy-fetched on first expand only) loads `GET /api/connectors/availability` and renders all 25
connector toggles grouped into six fixed-order categories: Identity, Cloud, Database, Email &
Broker, OT/ICS, and Source & API — matching the CLI's `connectors.enable_*` surface field-for-field,
not a dashboard-only subset.

**Unavailable connectors are shown, never hidden.** A connector whose required optional extra is not
installed on the server appears as a disabled toggle with its reason always visible, followed by
the server's install hint where one is mapped to the connector — no hover required. (The hint text
currently spells the package `quirk`; the PyPI package is `quirk-scanner`, so install
`'quirk-scanner[<extra>]'`.) This is advisory only: even if
you could somehow force the toggle on, submitting a job that would run an unavailable connector is
rejected server-side with an HTTP 422 that names the connector and the reason, including when the
request bypasses the dashboard entirely and calls the job-creation API directly. The disabled switch
is a convenience that saves you a failed submission; the actual guarantee is server-enforced.

**Credential entry.** Toggling on a connector that needs a credential (e.g. AD CS, PostgreSQL/MySQL
database scanning, SNMP community string, broker or SNMPv3 credentials for the default host)
reveals a masked credential input. Every credential field is:

- **masked** as you type, like a password field;
- **never saved** — the value is used only for that one scan submission, is not written to the job's
  stored config, and does not persist across page reloads;
- **empty again after submission** — you must re-enter it on every scan you submit, by design.

Cloud connectors (AWS, Azure, GCP) show an ambient-credentials note instead of a field — they use
your environment's or instance's own credential chain (IAM role, service principal, application
default credentials) and have no dashboard-fillable secret.

**Enabling a connector with no credential supplied is allowed, not blocked.** Submission succeeds
rather than the job being rejected. Two checks run before launch, and both only warn. The panel
shows a non-blocking amber note beneath a connector that is enabled with every credential field
blank. At submit time the server also returns blank-credential warnings (`credential_warnings`) for
AD CS, Database, SNMP and Vault (not Broker), and the job page repeats them. Neither warning stops
you from submitting. The wording says what will happen. The panel sees only the form, so for Vault it
reads "Unless a Vault token is already configured on the server (config.yaml or VAULT_TOKEN), the Vault
phase will be skipped and recorded as missing credentials". The server also counts a token from
`config.yaml` or `VAULT_TOKEN`, so its `enable_vault` warning fires only when no token is set anywhere,
and says the phase will be skipped. For the others, the scan still tries the connector without
credentials and reports whatever error it gets, for example a failed login.
Once the scan is running, the Vault phase is the only one that skips for a missing credential: with
Vault enabled, a Vault address set, and neither `vault_token` nor a `VAULT_TOKEN` environment
variable, the scan records a `missing-credentials` skip for that phase in its Scan Coverage
disclosure (see `docs/report-interpretation.md` §22). Other credentialed connectors run without a
credential and report their own errors.

**`GET /api/connectors/availability`** is the auth-gated endpoint the panel reads. Once a dashboard
API token is configured it requires that token, like every `/api/*` route except `/api/health` and
`/api/config` (with no token configured, it answers without credentials), re-probes
every connector on each call (the response is not cached; connectors that gate on a scanner module's
import-time flag, such as GCP, Kubernetes and Vault, only notice a package you just installed after
`quirk serve` restarts), and returns each connector's `available` flag, `reason` (when unavailable),
and `install_hint`. There is no `docs/api-reference.md` yet; this section is the interim
documentation for that endpoint.

**Setting connector targets and endpoints (PARITY-05/PARITY-06, Phase 197).** Toggling on a
connector that has target-list, endpoint, or identifier fields reveals them beneath its toggle —
in the same place a credential input would render, stacked below it when both are present. These
fields render **only when the connector is both available and ON**, so an OFF connector shows none
of them.

- **List fields** (e.g. "JWT Targets", "Container Targets", "GKE Clusters") are one free-text
  `<textarea>`, comma- or newline-separated (unlike the main scan-level Targets field, which is
  comma-separated only). Clearing a list field back to blank **deletes the key from the submission**
  rather than sending an empty list — this delta-only semantics means an untouched form produces the
  exact same submit body and Effective Config query string as before this phase (D-08).
- **GKE/AKS clusters** use a compact pairlist syntax instead of plain hostnames:
  `name@location` for GKE (e.g. `prod-cluster-1@us-east1`), `name@resource-group` for AKS (e.g.
  `prod-aks@rg-prod`). An entry missing the `@` separator is dropped from the submitted list and
  surfaced with a visible amber "N entries are missing the required name@location format" count
  — it is never silently discarded and never silently submitted half-formed.
- **The amber "enabled with no targets configured" hint** appears when a connector with one or
  more list-typed fields is ON and every one of those fields is blank. It reads: "{Connector
  label} is enabled but has no targets configured. The scan will run but this connector's list is
  empty, so it has nothing to check. Add targets above, or submit anyway." This is the dashboard
  surfacing of the same "target-guarded, inert until populated" behavior documented in the
  `requires-targets` reason tag above (e.g. `enable_jwt` shipping `true` but doing nothing until
  `jwt_targets` is set) — toggling one of these connectors on alone is no longer silently a no-op,
  because the panel now tells you it needs targets.
- **`k8s_kubeconfig` is a server-side path, not a file upload.** Its helper text reads: "Path to a
  kubeconfig file readable by the QU.I.R.K. server process. Not a file upload — enter the
  server-side path." Whatever you type must already exist and be readable on the machine running
  `quirk serve`, not your own workstation.
- **`vault_tls_verify`** renders as a pre-checked Switch (the config default is `true`) — you must
  explicitly uncheck it to disable TLS verification for the Vault connector; the field is never
  silently defaulted off.
- **AD CS CA Certificate File** (`adcs_ca_file`) is a path on the server, not a file upload.
- **Identifier fields are never masked.** `adcs_user`, `pg_scanner_user`, `pg_scanner_database`, and `mysql_scanner_user`
  are plain, visible text inputs — unlike the masked credential fields above, these are
  identifiers that land in the job's stored `config.yaml` in cleartext by design (D-04); only the
  matching password/token fields are masked and non-persisted.
- **A field you have touched shows a small accent-coloured "Set" badge (teal in 5.25.0, violet from
  5.27.0)** next to its label — the same visual language as the connector-level "Set" badge,
  now also available per-field.
- **Rejected values return a 422 naming the field**, at both submit and the Effective Config
  preview — e.g. an out-of-range timeout or a malformed cluster entry. At submit, an unavailable
  connector is rejected with a "Scan rejected: " banner that names the connector and the reason;
  a malformed value is rejected with an inline error that starts "Value error, ", such as
  `'smime_timeout' must be between 1 and 300`, `Unknown connector key(s): {key}` for a typo'd field
  name, or `'{key}' is not a recognized connector overlay field (must be a known enable_* toggle or
  one of the supported connector detail fields)` for a real-but-out-of-scope field like a secret.
  The preview returns the same 422 for the same values, but its panel shows only the generic
  "Effective config unavailable" notice. Submit and preview share one validator, so they agree on
  every accept/reject decision (PARITY-06).

See [`docs/configuration.md`](configuration.md#connector-detail-fields-settable-from-the-dashboard-parity-0506-phase-197)
for the full detail-field reference (types, defaults, bounds, gating flags).

**Phase 250 changes to this panel.** The **Kerberos** group gains a **Kerberos probe principal** field
(`kerberos_probe_principal`, a principal name such as `Administrator`, not a password), and a new **Code
Signing** group offers the switch plus **Code Signing LDAP Targets**, **Code Signing Search Base** and
**Code Signing Timeout (seconds)** (1 to 300); a dashboard job with the switch on passes
`--inventory-code-signing`. Three switches no longer appear because they changed nothing on a dashboard
scan: `enable_nmap` (use the top-level **Enable nmap discovery** checkbox), `enable_recurring_otics`
(scheduler-only, set it in the schedule's scan config) and `enable_authenticated_mode` (needs the CLI
`--auth-*` credential references). An old client that still sends one of them inside `connectors` is
accepted and the key is ignored. In `config.yaml`, `connectors.enable_nmap: true` and
`connectors.enable_codesign: true` are now honoured (an explicit `--discovery` or
`--inventory-code-signing` flag still wins), which is a behaviour change: a config that carried them as
inert values will now run nmap discovery or the code-signing inventory.

### 3.1.5 Advanced scan fields — TLS ports, enumeration depth, timeouts, concurrency, data classification (PARITY-04, Phase 194; PARITY-08/09, Phase 198)

The New Scan page carries an "Advanced" section directly below the Connectors panel (§3.1.4) and
above the Effective config preview (§3.1.2). **It is collapsed by default** — clicking the
"Advanced" label with the chevron expands it; nothing inside is fetched or evaluated until you
open it. It remains a single panel — Phase 198 added two new field groups inside it, not a second
panel.

Inside, the panel exposes 24 controls, in these groups:

- **TLS Ports** — a free-text comma-separated port/range list (e.g. `443,8443,9000-9010`) that
  overrides `scan.ports_tls` for this scan only.
- **TLS Enumeration Mode** — a Fast/Deep dropdown. There is no "Off" option; see
  [`docs/configuration.md`](configuration.md#advanced-scan-fields-reference-parity-04-phase-194-parity-0809-phase-198)
  for why (D-19).
- **Send SNI during TLS probes** — a switch controlling `scan.include_sni`.
- **Timeouts** — the original default/TLS/SSH timeout fields (seconds). The retry and backoff
  controls were removed because `scan.retry` is retired (no scanner ever retried). A saved job or
  clone that still carries retry fields submits normally; the fields are ignored and a warning is
  logged.
- **Per-Scanner Timeouts** — a new compact grid of 11 short-labeled numeric fields (Fingerprint,
  JWT, Container, Source, DNSSEC, SAML, Kerberos, Vault, DB Connect, Broker, Email), each
  overriding that scanner's individual timeout (DNSSEC and SAML apply it as a per-target deadline; a
  Kerberos target can take up to 4 x its value in total). Accepted range
  is 1-600 seconds — wider than the three original timeout fields' 1-300 bound; see D-11 in the
  configuration reference for why the bounds intentionally differ.
- **Concurrency** — a new group of 5 worker-pool-size fields (Scan, Fingerprint, TLS, SSH, Motion
  concurrency), 1-500 each. Motion concurrency is the shared worker pool for email and broker
  connector scanning.
- **TLS-Designated Ports** — a second port/range field beside TLS Ports, overriding
  `scan.tls_designated_ports`: a plaintext HTTP service found on a port listed here is reported
  as the HIGH "HTTP on TLS-designated port" finding, in addition to the well-known TLS ports.
  Nothing is scanned differently: the field only changes how a plaintext answer on those ports is
  reported. Same comma-separated format and inline format validation as TLS Ports. The value you set
  reaches that scan's own report; dashboard views of a scan (Findings, Trends, notifications) use the
  console's configured list, not a per-scan one, so they can differ for a scan run with a different
  list (ledger `261222-designated-ports-not-persisted-per-scan`).
- **Data Classification** — a Public/Internal/Confidential/Regulated dropdown controlling
  `assessment.data_classification`; see D-21 in the configuration reference for why there is no
  fifth option.

No control exists for `scan.openapi_spec_path` or either hardware retention-days field — these are
recorded, intentional gaps (D-04); see the configuration reference for why.

**Every control here is advisory client-side only; the server's 422 response is authoritative.**
The Input field for TLS Ports shows an amber hint if you type something that doesn't look like a
port/range list, but that hint is a courtesy — the actual validation happens server-side when you
submit, and a rejected value returns a full-width 422 banner naming the offending field.

**While the Effective Config preview is expanded, every edit updates it live.** A value you set
appears badged "Overridden" to distinguish it from a built-in default or a scan-profile preset
(§3.1.2); clearing a field removes the override, and a value the server rejects turns the panel
into the "Effective config unavailable" notice. The Advanced panel follows the
same rule as the Connectors panel: a scan profile never overwrites a value you set, so an explicit
`fingerprint_concurrency: 200` stays `200` under the quick profile, while a value you left unset
gets the profile's value as before (`--safe-mode` still clamps explicit values). See "Dashboard form vs. presets
precedence" in [`docs/configuration.md`](configuration.md#dashboard-form-vs-presets-precedence)
for the full mechanism (delta-only writes, `_user_set_fields`, overlay-merged-last).

### 3.1.6 Exposure Map tab — attack-path visualization (MAP-02, Phase 195)

The dashboard sidebar carries an "Exposure Map" nav entry, opening a read-only
`/exposure-map` tab (no write actions, auth-gated like every other dashboard tab). It
renders a node/edge graph of verified-only relationships between scanned endpoints, sourced
exclusively from `GET /api/exposure-map`, with no client-side data fabrication — see
`docs/report-interpretation.md` §23 for the full client-facing explanation of what the graph shows
and how to read an edge's evidence tooltip.

Two things operators should know that are specific to how this tab behaves, not what it means to a
client:

- **A zero-edge graph is an honest, expected result, not a failure.** Most scans will not populate
  any edge type (shared SPKI fingerprints, confirmed hardware crypto-bridge chains, or a shared
  certificate authority) unless the target environment actually has that condition. Seeing the
  "No path data available" empty state after a scan completes normally does not indicate anything
  went wrong with the scan or the tab.
- **The tab is read-only.** There is no "declare a reachability path" or "mark crown jewel"
  action anywhere in the UI. Crown jewels are declared in the config file as
  `assessment.crown_jewels` (hosts, IPs or FQDNs) and are highlighted on the map; everything else
  on this tab is derived at read time from existing scan data, so there is nothing else to
  configure or maintain for it.

### 3.1.7 Report deliverable downloads (DELIV-01/DELIV-02, Phase 209, first released in 5.25.0)

The Executive page's header row carries a five-format download button group — HTML, PDF, DOCX,
CBOM (JSON), CBOM (XML) — beside the pre-existing Export PDF button. The buttons follow the scan
selected on the page; with no scan selected they use the reports of the scan the page shows (the
latest complete scan, see "What latest means now" below). Every Scan History row also has a
**Reports** button that opens a dialog listing that scan's formats (loading, no-reports and load-error states included) and downloads any available
one. The group is backed by two latest routes and two per-scan routes, all auth-gated, under
`quirk/dashboard/api/routes/reports.py`. See
`docs/report-interpretation.md` §26 for what each format contains and the difference between these
downloads and the Export PDF button; this section documents the endpoints themselves.

**Export PDF follows the scan on screen (Phase 268).** With a scan selected, the PDF prints that scan.
With none selected, it prints the scan the page shows by its run key. For a legacy or sensor-only
session that has no run key, the page asks the server to check that the latest scan is still the one
on screen, and the server refuses with `QRK-DASHBOARD-016` ("Reload the page and export again.") if a
newer scan finished. A scan id that no longer exists is answered at once with `QRK-DASHBOARD-005`
(not found), and the browser is never started. The Playwright install hint appears only when the
server reports that the browser is unavailable.

**`GET /api/reports/latest/manifest`** — returns every format's availability, never empty and
never 404/500:

```json
{
  "scan_time": "2026-09-14T04:22:13.439767+00:00",
  "stamp": "20260914-041322",
  "formats": {
    "html":      {"available": true,  "reason": null},
    "pdf":       {"available": true,  "reason": null},
    "docx":      {"available": false, "reason": "DOCX requires the optional extra: ..."},
    "cbom-json": {"available": true,  "reason": null},
    "cbom-xml":  {"available": true,  "reason": null}
  }
}
```

(The real `docx` reason is `DOCX requires the optional extra: pip install 'quirk-scanner[docx]'`;
the PyPI package is `quirk-scanner`.) When no known dashboard job or
scheduled run has a report set, an unreadable config or a missing output directory degrades to every
format reporting `available:
false` with reason `"No scan has run yet."` rather than raising an error — the same
fail-to-safe-empty-value approach the Exposure Map's crown-jewel loader takes
(`quirk/dashboard/api/routes/exposure_map.py`).

**`GET /api/reports/latest/{format}`** — downloads one artifact. `{format}` accepts exactly five
values: `html`, `pdf`, `docx`, `cbom-json`, `cbom-xml`, returning `text/html`,
`application/pdf`, the DOCX OOXML media type, and `application/json`/`application/xml`
respectively. **Any other value returns 404, by design** — the route never accepts a filename or
path fragment from the client; it resolves the on-disk filename itself from a fixed
format-to-template map, so an unlisted or malformed value is a routing miss, not a validation
error to work around. An older scan's artifacts are requested through the per-scan routes below.

**Auth is required once a dashboard API token is configured, same as every other dashboard API
route except `/api/health` and `/api/config`** (see `docs/configuration.md` § Dashboard
Authentication) — a Bearer token or `X-API-Key` header. With a token configured, a plain browser
navigation to the URL, or a naive `curl` without the header, returns `401` — and a saved `401`
response body looks exactly like a corrupt download. With no token configured (which `quirk serve`
allows on a loopback bind), these routes, like the rest of the dashboard API except
`/api/sensor/push`, answer without credentials. The correct
invocation:

```bash
curl -H "Authorization: Bearer $QUIRK_API_TOKEN" \
  -o report.pdf \
  "http://127.0.0.1:8512/api/reports/latest/pdf"
```

**`GET /api/scans/{scan_id}/reports/manifest`** and **`GET /api/scans/{scan_id}/reports/{format}`**
(Phase 251) — the same two answers for one specific scan. `{scan_id}` is the scan's run id, the
`scan_run_id` string the Scan History page and `GET /api/scans` return. The manifest has the same
shape as the latest one and never 404s or 500s: an unknown id, a scan that is still running, a scan
recorded by a sensor push (its report files are not on this server) and a scan whose files were
removed all answer 200 with every format `available: false` and a reason, either `"This scan is
still running. Reports appear here when it finishes."` or `"No report files were found for this scan
on the server."`. A format that failed to render for the scan reads `"This format failed to render
for this scan. Check server logs."`. The download route accepts the same five `{format}` values
and returns 404 for any other value or when the file is not there. Auth is the same as the latest
routes.

```bash
curl -H "Authorization: Bearer $QUIRK_API_TOKEN" \
  -o report.pdf \
  "http://127.0.0.1:8512/api/scans/<scan_id>/reports/pdf"
```

**How a scan is matched to its files, and why only known scans are served.** The files are stamped
with the moment `write_reports()` rendered them, not with `scan_run_id`; on a long scan the two
instants can differ by the scan's full duration. `run-stats-<stamp>.json` records `started_utc`,
which equals the scan's `scan_run_id`, and that field is the join key. The server looks the id up in
an index of three places it controls: dashboard job directories (`output/jobs/<job id>/`, from the
database's job rows), the output path of each scheduled run, and the configured output directory
(`output.directory` of the config named by `QUIRK_CONFIG_PATH`, default `./config.yaml`, plus its
`scheduled/` subfolders). A run-stats group is served only when its `started_utc` matches a scan
this server's database knows; a report set the database has no record of is never served, by id or as
"latest". The id is only a lookup key: it is never used to build a file path, and the filenames come
from the fixed format-to-template map. Job directories are resolved relative to the server's working
directory, so run `quirk serve` from the same directory that started the jobs. Run the scheduler
and `quirk serve` from the same directory too, so that scheduled runs recorded with a relative output
path by an older version still resolve (new scheduled runs store an absolute path). A relative path
that does not resolve is logged once as a warning and that run's reports are not served.

**What "latest" means now.** `GET /api/reports/latest/manifest` and `/latest/{format}` return the
reports of the scan the Executive page shows, the same scan `GET /api/scan/latest` resolves: the one
with the newest `scanned_at`, counting complete runs only. Its files are looked up across dashboard
jobs, scheduled runs and the configured output directory. If that scan has no report files on the
server, every format is unavailable with the reason "No report files were found for the latest scan
on the server." and `/latest/{format}` answers 404 with that text; no other scan's report is
served in its place. Only when no scan with a run id is shown (no endpoint rows, or rows that
predate scan run ids) do the latest routes use the newest database-known report set across those
three places. If that also finds nothing and the configured output directory holds no
`run-stats-*.json` file at all, they fall back to its newest `report-<stamp>.html` group and report
`scan_time` as `null`. There is still no filename parameter on either route family.

**Score parity across the two pipelines (Phase 210 XSURF-01..04, Phase 211 legacy-TLS/plaintext-HTTP
fix).** These download endpoints and the Export PDF button read different artifacts (see
`docs/report-interpretation.md` §26 for the full account). For one persisted scan the report
pipeline and the dashboard pipeline are asserted to agree on the **headline score**, the
**CRITICAL finding count** and the **certificate count**
(`tests/test_cross_surface_parity.py`), and on the Modern TLS subscore for the legacy-TLS and
plaintext-HTTP vocabulary (`tests/test_evidence_finding_vocabulary_parity.py`).

**A scoring input changed, which matters if you compare an old scan's score to a new one.** The
"Legacy TLS versions present" Modern TLS contributor is no longer derived from the count of ALL
LOW-severity findings (a proxy any newly-added LOW-severity finding class could silently inflate);
it is now derived from which endpoints actually accept TLS 1.0/1.1, and it also counts endpoints
that offer only SSLv2 or SSLv3, so an SSLv3-only server no longer scores higher than a TLS 1.0-only
one. **If you re-run an older scan
and its Modern TLS subscore moves relative to what was reported before this change, that is
expected and correct** — not a regression.

**The finding vocabulary now matches.** The finding title `"HTTP on TLS-designated port"` is emitted on
both surfaces: a plaintext-HTTP service on a TLS-designated port is HIGH on the report and on the
dashboard. An HTTP service on a TLS port that also answers over mutual TLS is an INFO "mTLS required"
note on both, not a HIGH "Unencrypted HTTP service".

**Designated TLS ports apply on every surface (Phase 266).** The merged sensor view (both
`quirk sensor merge` and the dashboard's auto-merge), scheduled-scan notifications, Trends and the
dashboard's per-scan views (the scan's findings list and a finding's detail) read
`scan.tls_designated_ports` from the console's config, the same file the dashboard reads
(`QUIRK_CONFIG_PATH`, else `./config.yaml` when the database sits beside it, else the `--config`
given to `quirk sensor merge`). A plaintext HTTP service on a port listed there is "HTTP on
TLS-designated port" on all of them, as in the per-scan report. Known limit: no per-scan config is
stored, so these surfaces re-derive with the console's current ports. A scan run with a per-job
config override, or with another `--config` whose designated ports differ from the console's, shows
the finding in its own report but is re-titled with the console's ports on these surfaces, and a
later edit to the console config re-titles older scans there too.

This agreement is regression-gated for a scan scored with the default calibration, not a guarantee
the two pipelines can never diverge. If an operator observes the **headline score, a subscore, the
CRITICAL count, or the certificate count** differing between a downloaded report and the
dashboard's live view for the same scan, check first for the known cause of a score difference:
the scan ran with a list of TLS-designated ports that differs from the console's, which the
merged, notification, Trends and dashboard views do not use (see above). The calibration is no longer a cause. A scan records its profile and
`intelligence.calibration_overrides` when it runs, and the report, the Executive view (including
an older scan opened by scan id), Scan History, both sides of Compare, Trends and the scheduled-scan
notification all score it with those recorded values. A scan stored before this was recorded is
scored with its dashboard job's profile, or `balanced`, and says "Calibration not recorded for
this scan; scored as <profile>." Any other divergence is a defect to file.

### 3.1.8 History, Trends and Compare counts, running scans, and drift notifications (Phase 237, COUNT-01..07)

From 5.29 the dashboard's count surfaces agree with the Findings page:

- **Scan History and the Trends timeline** count derived findings (one per finding; Critical and High
  together read as High), not endpoint rows. For scans recorded before 5.29 the numbers move
  when you reopen the page, and for cloud scans they sometimes go down. This is the corrected number, not a regression. The
  report and the dashboard now derive the same findings, with the same titles and severities, so the counts
  agree on every severity, Medium and Low included, for a scan scored with the default calibration. A scan
  recorded before this release is re-derived from its stored rows, so its counts can differ from the
  report you downloaded at the time.
- **Trends** keys findings by host, port and canonical title, so a severity change is one transition and a
  certificate-expiry day count is not churn. From 5.30 (Phase 245, COUNT-08) the key also carries an
  instance for JWKS key findings (a digest of the key material, not of the JWKS location) and weak SAML certificates (the certificate
  serial), so several weak keys on one JWKS URL count separately in Trends, Compare and notify, the
  same as in Scan History and the report. See `docs/report-interpretation.md` §15.
- **Compare** shows **Finding** and **Port** columns on its Added and Removed tables.
- **Trends scan errors:** `targets_unreachable`, `auth_failed`, `missing_credentials`, (Phase 238) `unexpected_response` and (5.30) `scanner_error` are regressions;
  `missing_extra`, `missing_binary`, `internal_target_refused` and (5.30) `coverage_gap` and `privilege_fallback` stay advisory. A connector that failed
  against all N of its targets counts N. For database, Kubernetes and cloud connectors, a full outage may read up to 2N because
  the forwarded in-band error rows count as well. A broker failure counts once (its per-target row carries it).
- **Export PDF** (`/print`) now includes a "Scan Coverage" subsection listing what ran and each skip reason.
- **Executive Skipped badge** lists every connector that did not run, and a connector error row that carries no
  category shows as **Failed** instead of vanishing.

**Running and Incomplete scans (D-24).** Scan History shows a scan that has not finished with its score
and counts withheld. Only a dashboard-launched job can show **Running**. An in-progress CLI or scheduled scan shows
**Incomplete**, because it has no job row, only checkpoints. If the dashboard server process dies mid-scan, that job
keeps showing **Running** until you restart the server or open the job's status page, which reconciles it
(ledger 261116-dead-dashboard-job-shows-running). The Executive page, the sidebar scan date, Trends and
notify all keep reading the **last completed scan** while a newer one runs. Scans recorded before 5.29 have no
checkpoints and read as complete.

**Sessions that could not be scored (Phase 264).** If scoring one session raises an error, Scan
History and Trends still load. Scan History keeps the row and shows a neutral **Score unavailable**
badge with `—` in its count cells (never `0`); its Compare box stays enabled. Trends leaves that
session's point off the chart and adds a line under it: "{N} session(s) could not be scored and are
not plotted." The server log records the reason for each such session.

**Checkpoints on every scan path.** CLI and scheduled scans now write checkpoint rows the way dashboard scans do, so
`--list-resumable` also lists interrupted CLI and scheduled runs (see section 13) and History shows them as
Incomplete while they run.

**Notify (scheduled-scan drift alerts).** A scan-error regression now fires the alert and the message prints
"Scan errors: N new"; when no new HIGH finding exists the Slack header reads "QUIRK Scan-Coverage Alert" and the email
subject names the new scan errors. Notify also now fires on new TLS HIGH findings, which it effectively never
did before 5.29 because the old delta ignored them. Notify skips a failed or interrupted scheduled run (D-22) so the
previous pair is not re-alerted, and never alerts on scan errors when there is no previous scan (D-23). Known limit: a scheduled
run that completes while a newer dashboard scan is running has its alert skipped and not re-sent.
The alert scores each of the two scans it compares with that scan's own recorded calibration, so
its score is the number Trends shows. When the two calibrations differ, the score trigger
re-scores the previous scan under the current scan's calibration and tests that like-for-like
delta, so a real drop still alerts after a calibration change and the change alone does not; the
alert names both calibrations and the like-for-like delta, and the server log records the change. There is no notification for the merged (multi-sensor) view.

### 3.1.9 Identity page JWT/JWKS card, JWKS and certificate findings, and unexpected-response (Phase 238, IDENT-05..07, DETECT-06/07)

**Identity page.** The Identity page now shows six protocol cards in this order: Kerberos,
SAML/OIDC, JWT/JWKS, DNSSEC, S/MIME and AD CS (one column on a narrow window, a grid at medium widths,
a wider grid on a wide window). Since Phase 279 the Findings page protocol filter lists 27 options in six groups plus All Protocols (§3.1.9a).
S/MIME and AD CS findings, and the Kerberos and DNSSEC findings, now appear on both the report and the
dashboard: "Kerberos weak etype: *name*", "DNSSEC: *condition*", "S/MIME certificate uses a weak
signature hash", "S/MIME certificate uses undersized RSA key", "S/MIME certificate expired", the AD CS
CA, template and escalation titles, and the INFO "AD CS escalation checks not observable over LDAP"
(see report-interpretation.md for each title and severity). The JWT/JWKS card counts the JWT findings of the scan and reads the
`jwt_scanning` coverage record, so it shows a label (Ran, Skipped, Failed, Incomplete or Not Scanned, see §3.1.9a) even when no key was weak. A
scan recorded before the card existed reads Not Scanned. When the page has no identity findings,
the empty state lists the Kerberos, SAML, JWT and DNSSEC phases; with no coverage data it reads "No
identity protocol findings in this scan — enable Kerberos, SAML, JWT, or DNSSEC scanners in
config.yaml and run a scan."

**JWKS findings.** A key in a target's published JWKS raises "JWKS key declares alg:none" (CRITICAL),
"JWKS publishes secret key material" (CRITICAL), "JWKS key uses a symmetric (HMAC) algorithm" (HIGH)
or "JWKS key uses undersized RSA key" (HIGH), one finding per key, on the report, the Findings page
and the Identity page. They lower the score only through the severity ceiling, so an estate that
already holds an open CRITICAL keeps the same score (see `docs/report-interpretation.md` §31).

**Certificate and mTLS findings.** A TLS leaf signed with SHA-1, MD5, MD4 or MD2 raises "TLS
certificate uses a weak signature hash" (HIGH for a CA-issued leaf, LOW for a self-signed one). An
endpoint that requires a client certificate reads INFO "mTLS required" on the Findings page as well
as the report, including TLS 1.3 servers that reject the client only after the handshake; such a row
keeps its certificate findings. The post-handshake check listens first and sends one `GET /` only on
ports that are not well-known non-HTTP TLS ports, so mail, directory and similar TLS services get no
HTTP request.

**`unexpected-response`.** A SAML or JWT target that answered with something other than the expected
document reads `skipped` with reason `unexpected-response` when no target qualified. The Scan Coverage
chip shows it in orange, the detail names each target and what it returned, the Identity card note
reads "a target answered with something other than the expected document", and the skip counts toward
the confidence rating's probe-error ceiling, not the readiness score. Fix the configured URL. Dashboard sentences show the reason in words, never the internal
outcome code; the raw reason slug appears only in the Scan Coverage detail table.

### 3.1.9a Identity cards, Findings filter, risk class, Data in Motion tab and Executive counts (Phase 279, DASH-17..19)

**Upgrade note.** After the upgrade the Executive counts, the badges and the Data in Motion severities can
change with no change in the estate. No score moved: scores, subscores, finding keys, ticket fingerprints,
closure keys and the findings JSON file are identical. The Executive sentence now counts findings by their
`quantum_risk_class`; on the 171 fixture families harvest-now findings went from 61 to 67 and at-risk findings
from 5 to 18, with 191 findings before and after (the table and the reasons are in `docs/report-interpretation.md`
§32.6).

**Identity cards.** The word "Clean" is gone. A card reads Critical, At Risk (HIGH), Needs Review (MEDIUM),
Low Risk (LOW) or, with only INFO findings, Info only. With no finding above INFO it reads Incomplete when a check
did not finish (a failed SAML or JWT target, a failed AD CS enumeration, a Kerberos check with no usable answer)
or when the phase tried and got no result (also when a phase refused for a policy reason, such as an internal-target
refusal, left another target without a result: the note then reads, for example, "internal targets refused by server
policy; 1 other target gave no result"), Failed when the scanner stopped with an error, Skipped when the
phase was not run for a configuration reason, Ran, or Not Scanned. Under the label a note says "1 check was not
completed" or "{n} checks were not completed" whenever a check did not finish, also beside a severity label.
A directory with AD CS and no other finding still reads Info only with one finding, the INFO "AD CS escalation
checks not observable over LDAP". With `?segment=` the findings and the unfinished-check counts follow the segment,
but the phase record (Ran, Skipped, Failed) is scan-wide.

**Findings page.** The protocol filter lists All Protocols and 27 options in six groups, TLS, SSH, HTTP, Unknown service; Kerberos, SAML/OIDC,
JWT/JWKS, Bearer tokens, DNSSEC, S/MIME, AD CS; Email, Brokers; API specification, REST fuzzing, Containers,
Source code, Code signing; AWS, Azure, Google Cloud, Kubernetes, Vault, Databases, Object storage; and Scan notices and
Other. When a filter leaves no row the table says "No findings match the filters."; a selected protocol adds "A protocol
with no findings may not have been scanned.", a search or severity alone does not. Failed SAML and JWT targets, and the finding "JWKS fetched with TLS certificate verification disabled", are
listed under **Scan notices**, not under their protocol. Other catches any finding whose protocol the list does
not know. The Quantum Risk column shows the class the server sets (Vulnerable, At Risk, or a dash for no class; a quantum-vulnerable
Ed25519, Ed448, DSA or bare EC certificate key is Vulnerable); the
Source column names the scanner that wrote the row, or "Not recorded" for a blank source. `/print` and the HTML
report still show the sentence, so an At Risk finding with an empty sentence shows a dash there.

**Data in Motion tab.** A broker or mail row with a weak-suite verdict is HIGH on the tab as in Findings, non-PFS mail
is MEDIUM, and a row with no TLS version reads INFO "TLS not confirmed". Broker tables carry a Finding column and a
severity badge (in the Protocol column) instead of OK, and a "Worst: {severity}" pill sits beside each family. A cipher
suite name wraps only after an underscore. The tab still lists clean TLS
endpoints (LOW) and a broker on TLS 1.0 or 1.1 (HIGH) that Findings does not list, and a mail server on TLS 1.0
or 1.1 with sound suites is LOW on the tab and has no finding.

**Colours.** Label badges keep their colour on hover. The `/print` HIGH label and Safe chip, and the HTML and PDF
report's CRITICAL, HIGH, LOW and INFO badges, were changed to meet 4.5:1 contrast; only those colour values moved.

### 3.1.10 Server Settings page (Phase 250, ADMIN-04)

**Server Settings** (the seventeenth sidebar item, route `/settings`) edits ten server-wide settings
without hand-editing `config.yaml`. It is for operators who run `quirk serve` for a team and need to
change scan policy on the running server.

**It needs an API token.** With no `QUIRK_API_TOKEN` set the page shows "Server settings are turned off"
and the API refuses; set `QUIRK_API_TOKEN` on the server, restart the dashboard and sign in. Writes also
need the CSRF header the dashboard already sends.

**Layout.** Each setting shows its effective value and a **source badge**: an admin setting saved on this
page, the value from `config.yaml`, or the default. (An `environment` source and a locked control appear
only for a setting that has an environment variable; none of the ten has one today, so you will not see
it yet.) The page has five editable cards, each saved on its own: **Target security**
(`allow_internal_targets`, `trusted_targets`, `allow_cleartext_broker_probe`, `allow_insecure_jwks`, `allow_insecure_adcs_password`),
**Sensor pushes** (`require_current_sensor_push`, see §8.6), **Remediation aliases**, **Notifications**, and **Hardware data retention** (history and drift-event
retention, whole days from 1 to 3650). Below them are **Change history** and **Set in config.yaml only**.

**Trade-offs.** Each security switch shows its trade-off beside it. Turning on `allow_internal_targets`
lets scans reach private and loopback addresses (an SSRF risk if the token is shared),
`allow_cleartext_broker_probe` allows plain-HTTP broker probes, `allow_insecure_jwks` turns off
certificate verification for JWKS fetches, and `allow_insecure_adcs_password` lets the AD CS password travel
without a verified TLS connection. Saving a change that loosens one of these asks for
confirmation first ("Loosen target security?"). **Clear override** removes the admin value, so the setting
goes back to its `config.yaml` value, or the default if `config.yaml` sets none.

**Precedence is admin setting, then `config.yaml`, then default.** The server never rewrites
`config.yaml`; saved values live in the QUIRK database. If the server's `config.yaml` cannot be read the
page refuses to resolve (fail closed) instead of showing admin values over an unknown file.

**What the values govern.** They apply to scans started from the dashboard and to scheduled scans that
use no scan config of their own, and `allow_internal_targets` and `trusted_targets` are checked when a scan
or schedule is submitted. They do **not** change a CLI scan that you run with its own `--config`, and
they do not change a schedule created with an explicit scan config; those read their own file.
Dashboard-launched jobs now also inherit the server's remediation aliases and the two hardware retention
periods.

**Notification environment names must start with `QUIRK_NOTIFY_`.** In the admin layer a notification
credential is the *name* of an environment variable on the server (for example
`QUIRK_NOTIFY_SMTP_PASSWORD`), and the server refuses any other name with a 422. Without the rule, anyone
holding the API token could point `smtp_host` or a webhook at a host they control and name any process
secret, such as a cloud key, as the credential, and the server would send that value to them. Create the
variable in the environment of the `quirk serve` process and enter only its name on the page. Notification
blocks authored in `config.yaml` are not affected and may use any name.

**Channel validation and the `config.yaml` layer.** Saving an incomplete or mistyped channel (wrong value
type, `smtp_port` outside 1 to 65535, `timeout_seconds` outside 1 to 600, or a missing required field such as
`smtp_host`) is refused with a 422 and nothing is saved. The page shows notifications from `config.yaml` only
when `QUIRK_CONFIG_PATH` is set, because that is the file the scheduler reads. If the server's settings cannot
be resolved, starting a scan and the effective-config preview return 503 `DASHBOARD-014` rather than running
without your admin values.

**Change history.** Every saved change writes one audit row: the key, the old and new value, the time,
and the **token fingerprint**, the first 12 hex characters of the SHA-256 of the API token that made the
change (shown as `sha256:` plus those 12 characters). It tells two tokens apart without revealing either.
Secret values are never stored or shown.

**Settings that stay in `config.yaml`**, each with its reason, are listed at the foot of the page and in
`docs/configuration.md` ("Dashboard parity"): for example `security.api_token` (this page is protected by
it, so it cannot change it), `security.cors_origins` (read once at startup; a restart is needed), file
paths such as `assessment.logo_path`, report branding, SIEM and ticketing integrations, and install
topology.

*New API endpoints from this phase* (`GET /api/jobs/{id}/config`, `GET/PUT /api/settings`,
`DELETE /api/settings/{key}`, `GET /api/settings/history`) are not yet in an API reference:
`docs/api-reference.md` does not exist, so they are described here and deferred.

### 3.1.11 Health Check page (Phase 251, GUIFIRST-02)

**Health Check** (route `/health`, the sixteenth sidebar item, just before Server Settings) runs the same ten checks
as `quirk doctor` on the machine that runs the dashboard server (§6, `quirk doctor`): Python
environment, the `nmap`, `syft` and `semgrep` binaries, compliance freshness, the QRAMM module, the
database, configuration, network connectivity and the dashboard process. The checks run only when you
open the page or select **Run Health Check Again**; the page does not poll. The network check is bounded
at about five seconds. A summary reads "All checks passed", "Ready, with N warnings" or "N checks
failed", and a table lists each check with its status, details and a `Fix:` line when there is one.
Statuses are OK, Warning, Failed and Not applicable. The server has no dashboard probe of itself, so
the Dashboard process row is Not applicable and reads "You are viewing this page, so the dashboard is
running." Checks that `quirk doctor` treats as informational (the three binaries, QRAMM, network)
carry an Informational badge and never count as failures.

Two row details come from the server guarding the checks. If a check itself raises an error, that one
check shows Failed with "This check could not be completed because of an internal error." and the
other rows are unaffected; the error text is written to the server log, not shown. If an earlier
network lookup is still waiting on DNS, the next network check does not start another one and shows
Warning with "DNS lookup timed out (an earlier lookup is still pending)", so repeated runs against a
hung resolver do not pile up threads.

The page reads **`GET /api/doctor`**, which requires the operator token like the other dashboard API
routes when a token is configured (details such as paths and versions are server internals, so it is
never served unauthenticated). It returns `{"checks": [{"name", "status", "detail", "remediation",
"informational"}], "checked_at"}` and reads the server's own config (`QUIRK_CONFIG_PATH`, default
`./config.yaml`).

### 3.2 Active REST fuzzing (`--fuzz`) — interactive-only by design

`--fuzz` enables active REST crypto-posture probing against discovered OpenAPI endpoints. It
requires an OpenAPI spec (`--openapi-spec`, a local file or an in-scope HTTP(S) URL) and the
`[api]` extra (see
[`docs/configuration.md`](configuration.md#rest-fuzzing-active-crypto-posture-probes) for the full
flag reference and guardrail table). Three things every operator scheduling QU.I.R.K. runs needs
to know before wiring `--fuzz` into automation:

- **`--fuzz` requires an interactive terminal.** If stdin is not a TTY — piped input, a
  CI/CD job, a cron job, any headless invocation — the scanner refuses to run fuzzing at
  all. It prints coded error `FUZZ-001` and **exits non-zero (exit 2)**, and it does this
  before any scan work begins. This is deliberate, not a bug: an unattended job must
  never be able to authorize active probing of a client's live API on its own. If you see
  a cron or CI run fail with `FUZZ-001`, that is the gate working as intended — drop
  `--fuzz` from unattended/scheduled invocations, or run it manually from an interactive
  session instead.
- **A non-interactive `--fuzz` is refused, not skipped.** Releases up to 5.15.0 let a
  non-interactive `--fuzz` invocation complete with exit code 0 and fuzzing disabled, with only a
  stderr line saying so. Since 5.18.0 a non-interactive run refuses to start (`FUZZ-001`, exit 2).
  In an interactive session the scan does start, and fuzzing still needs something to fuzz: with
  no `--openapi-spec` (or the OpenAPI spec could not be loaded) the fuzz phase is skipped with no console
  message and the scan exits 0. The skip is recorded only as a `no-eligible-targets` entry in the
  scan's Scan Coverage disclosure. Answering the `CONFIRM` prompt with anything else also skips
  fuzzing while the rest of the scan continues.
- **`--fuzz-budget` has a hard ceiling, and values above it are rejected, not clamped.** The
  default is 50 requests; with `--fuzz`, values above the hard ceiling documented in
  [`docs/configuration.md`](configuration.md#rest-fuzzing-active-crypto-posture-probes)
  are rejected up front with coded error `FUZZ-002` and exit 2 — the scan does not
  silently reduce an over-budget request down to the ceiling and proceed. Values below 1 are
  refused too: `0` or a negative value fails with coded error `QRK-FUZZ-003` and exit 2, before
  the scan starts, because a budget that sends no requests would read as a clean API.
- **A spec given as a URL is fuzzed.** The OpenAPI phase fetches the spec once, inside scope and
  through the SSRF guard, and the fuzz phase reuses that same copy; there is no second fetch. When
  no spec was loaded (the file or URL could not be read, or the URL was out of scope), the fuzz
  phase records a `no-eligible-targets` skip with the reason "OpenAPI spec was not loaded; nothing
  to fuzz".
- **The fuzzer uses your `--auth-*` credential, under a narrow rule.** It sends the credential on
  its ordinary probes only, only over HTTPS, and only to the configured base host. It never sends
  it over plaintext HTTP, never to another host, and never on the forged-token probe of
  `--fuzz-jwt-alg-confusion`. Where the spec generator would send its own auth placeholder (a
  header or query parameter of the same name), the credential replaces it. Redirects are not
  followed. The secret is kept out of the scan's logs, findings and error messages, including the
  HTTP library's own debug lines. Pinned HTTPS connections check the server certificate against
  the host name while the connection stays on the address QUIRK validated.
- **`http_creds` is a statement about the spec, not a test result.** It is one MEDIUM row per
  run, emitted when the spec's top-level `servers` list has an `http://` URL and the spec declares
  authentication (`components.securitySchemes`, Swagger 2.0 `securityDefinitions`, or a top-level
  `security` list). It does not depend on whether you passed a credential, and no credential is
  ever sent to an `http://` URL to check it. Swagger 2.0 `schemes`/`host` fields are not read for
  this row; the OpenAPI scanner reads them for its own finding. Since 4.3, when the same scan also read
  a spec with a plaintext server, you see one HIGH "API spec declares a plaintext HTTP server" finding
  (with a sentence about the credentials) and not this MEDIUM beside it.
- **Fuzz results are findings that move the score (Phase 271, scoring v4.2).** The five result
  kinds (`alg_confusion`, `cipher_weak`, `tls_downgrade_accepted`, `hsts_missing`, `http_creds`)
  appear as findings in the findings list of the report, the dashboard and the /print page, with the
  titles and severities listed in [`docs/configuration.md`](configuration.md#rest-fuzzing-active-crypto-posture-probes).
  Since 4.3 the command-line report lists them too, and its score equals the dashboard's. They move the readiness score through the existing consequence ceilings, and only through them (the agility driver that also charged them in 4.2 is removed): one open CRITICAL
  finding (such as `alg_confusion`) caps the score at the top of the POOR band, and one open HIGH
  finding (such as `cipher_weak`) caps it at the top of the MODERATE band. A MEDIUM or LOW fuzz row
  carries no ceiling. `probe_skipped` and the missing-extra row stay inventory-only and raise no
  finding. `hsts_missing` is reported only for an HTTPS response, because a browser ignores the
  header over plain HTTP, and only when no successful (2xx or 3xx) HTTPS response in the run carried
  the header. Error responses are not judged.
- **The weak-cipher probe cannot prove a server refuses weak suites.** It can only offer the weak
  suites the scanning host's OpenSSL still builds. On current OpenSSL 3.x that is the NULL suites;
  RC4, 3DES and EXPORT suites cannot be offered. Anonymous and single-DES suites are not offered,
  because the weak-cipher check the TLS scanner uses does not count them. A fuzz
  run without a `cipher_weak` row therefore does not mean the server rejects weak suites: the TLS
  scanner's cipher enumeration is the authoritative check.

See [`docs/error-codes.md`](error-codes.md) for the full `FUZZ` error-domain cause/fix
text for `FUZZ-001`, `FUZZ-002` and `FUZZ-003`.

### 3.3 Report Branding, Templates, and Profiles (Phase 200, first released in 5.25.0 — RPT-01..RPT-04)

Reports can carry a client's own branding (cover logo, client/engagement identity text), an
operator-authored template override directory, and a named, reusable "report profile" that
bundles both. See [`docs/configuration.md`](configuration.md#report-block-phase-200-v525--rpt-01rpt-02rpt-03rpt-04)
for the full `report:` config key reference.

#### Three similarly-named flags — do not confuse them

QU.I.R.K. has three separate `--*profile` concepts. They are unrelated to each other and each
controls a different axis of behavior:

| Flag / config key | Controls | Values |
|---|---|---|
| `--profile` (CLI) / preset applied by `apply_profile`| **Scan** behavior — timeouts, concurrency, TLS enumeration depth, and whether email/broker scanning runs when the config leaves them unset | `quick` / `standard` / `deep` |
| `--score-profile` (CLI) / `intelligence.profile` | **Scoring calibration** — how heavily the agility, identity, data-at-rest and data-in-motion penalties are weighted (x0.7 lenient, x1.0 balanced, x1.4 strict) | `lenient` / `balanced` / `strict` |
| `--report-profile` (CLI) / `report.profile` | **Report branding/templates** — which saved branding+template bundle to apply to this run's deliverables | any saved profile name |

The three settings do not overlap: `--profile deep` does not change the scoring calibration or
branding; `--score-profile strict` does not affect timeouts or branding; `--report-profile housestyle`
does not affect timeouts or scoring. The scan profile can still move the score indirectly: a deeper
TLS enumeration, or the email and broker phases `standard`/`deep` turn on, can find more to score.

#### Saving and applying a report profile

```bash
# Save the report: block of an existing config as a named, reusable profile
quirk report profile save housestyle --config /path/to/config.yaml

# List saved profiles
quirk report profile list

# Apply a saved profile to a scan run (selects it by name; does not require --config to carry a report: block)
quirk --config config.yaml --report-profile housestyle
```

Saved profiles live at `~/.quirk/report_profiles/<name>.yaml`, redirectable via the
`QUIRK_PROFILES_DIR` environment variable (useful for CI, containerized runs, or per-client profile
directories). `quirk report profile save` overwrites an existing profile of the same name and says
so explicitly on stdout rather than failing or silently overwriting.

**Precedence — one unambiguous rule:** a value set explicitly in the engagement's own `config.yaml`
always beats the same field coming from an applied report profile. A profile only *fills in* fields
the engagement config left unset; it can never override an explicit value. Selecting *which*
profile to apply follows the same CLI-over-config precedent as `--profile`: `--report-profile` on
the command line wins over a config-declared `report.profile` for which profile loads — but the
loaded profile's *values* still lose to any explicit config field regardless of how the profile was
selected.

#### Report template overrides — the honest security posture

`report.template_dir` lets an operator override the packaged Jinja2 report templates with their
own `.j2` files (the operator's directory is searched first; the packaged template is the fallback
for anything not present there). Templates render inside a **sandboxed Jinja2 environment**
(`SandboxedEnvironment`) unconditionally — there is no config flag to disable the sandbox, and no
second, "trusted" template environment exists anywhere in the codebase.

State the division of responsibility plainly, because it is easy to misread as one guarantee when
it is really three:

- **The sandbox protects the HOST.** `SandboxedEnvironment` blocks Server-Side Template Injection
  (SSTI) payloads that try to reach Python internals (`__class__`, `__globals__`, attribute-chain
  escapes) from breaking out to the machine running QU.I.R.K. This holds even for a hostile or
  compromised override template.
- **Autoescape protects against scan-data XSS in the rendered HTML.** Scan-derived values (host
  names, finding titles, certificate subjects) are escaped by default so they cannot inject
  executable markup into the report.
- **The `| sanitize` filter is a second, narrower layer used on branding and free-text fields
  specifically.** If you write a custom override template and remove `| sanitize` from a field that
  had it, you are **weakening scanner-data XSS hardening for your own report** — the sandbox still
  protects the host, but the rendered HTML you hand to a client can carry unsanitized scan-derived
  text. This is a real, honest tradeoff, not a theoretical one: do not strip `| sanitize` from an
  override template unless you understand and accept that consequence for that specific field.

### 3.4 Score-Lift Badges and the Projected Score on the Remediation Roadmap (Phase 201, LIFT-01..LIFT-05)

A roadmap item whose resolution would raise the score carries a `(+N pts)` badge — the number of
readiness-score points this scan would gain if that one item were resolved, computed by a real second call into the
scoring engine over a copy of the scan's evidence, never a fixed points table. Items whose
resolution changes no scoring input (the three process/governance items, "Increase TLS
enumeration coverage" and "Standardize mTLS lifecycle operations") show no badge at all, and neither
does a modelable item whose rescore gains nothing. A badge is shown only for a positive gain, never
as `0 pts`. "Increase scan coverage" appears whenever any scanned endpoint recorded a scan error,
because that count is what the score penalises, and its badge is the points those errors cost
(since the Phase 234 code review; it used to need 20% or more of the probed endpoints in error).
Its text counts scanned endpoints ("Only 9 of 12 scanned endpoints (75.0%) returned crypto
evidence; ..."): closed ports, hosts that did not answer the liveness check and advisory rows
such as a skipped connector are not scanned endpoints, so they neither raise the item nor appear
in its figures.
The score driver behind it is labelled "Scan errors". A separate "Projected score if all items resolved:
{N}" figure is one additional independent rescore with everything resolved at once — it is
usually smaller than summing the individual badges, because the score's six domain subscores are
each capped at 25 and can only give up so much headroom. Neither number ever changes the
readiness score you see today; every surface that shows the projected number also shows, verbatim:
"Advisory — this projection is a simulation and does not affect the readiness score." See
`docs/report-interpretation.md` §7.1 for the full explanation, the exact list of unmodelable item
kinds, and worked examples across all report surfaces.

**Where it appears:** the CLI roadmap markdown and scorecard, the HTML/PDF and DOCX reports, and
the dashboard roadmap page — a per-item badge in the node detail panel, and a "Projected Score"
card directly above the Remediation Burndown card. The dashboard omits the card entirely (not a
placeholder) when the scan is unassessed or the projection could not be computed.

**The console "Migration Waves" table's second column changed meaning in the same phase
(BACK-51 / LIFT-04):** it now counts roadmap *items* per NOW/NEXT/LATER phase — labeled "Items" —
instead of raw findings bucketed by severity. This makes the console table agree with every other
roadmap surface, which already used the same categorization. A report generated before Phase 201
may show different NOW/NEXT/LATER counts than one generated after it for the same findings; that
is the intended effect of unifying the two previously-independent categorization systems into one.

---

## 4. Validation / Smoke Test

Before pointing QU.I.R.K. at a production estate, run it against the chaos lab in the
repository (`quantum-chaos-enterprise-lab/`; it is not part of the PyPI package) to confirm the
install is healthy and findings render correctly. The lab spins up
intentionally weak TLS, SSH, JWT, container, broker, and email targets via Docker
Compose profiles, with an oracle of expected findings per profile.

> See also: [`docs/chaos-lab.md`](chaos-lab.md).

To check that a scan wrote a complete set of outputs, run the output validator against its output
directory:

```bash
python -m quirk.validate --output-dir quirk-output
```

It takes the newest `intelligence-*.json` in that directory, checks that the other files from the
same run exist (findings JSON, executive, technical, scorecard and roadmap markdown, run stats, and
the CBOM in JSON and XML) and checks the intelligence file's required keys. It prints
`Validation PASSED` and exits 0, or lists the errors and exits 2. A fresh scan's output passes: the
validator accepts the roadmap object every scan writes, and still the older roadmap list, so it no
longer reports `intelligence.roadmap must be a list` for a healthy scan.

---

## 5. Troubleshooting

### 5.0 Looking up an error code

Scanner advisories and failures carry a bracketed code such as `[QRK-INSTALL-001]` or
`[QRK-CONFIG-001]`. To see the full catalogue — every code, its meaning, and its
remediation — without leaving the terminal:

```bash
quirk errors                 # human-readable table
quirk errors --dump-md       # the Markdown source of docs/error-codes.md
```

In a source checkout, `docs/error-codes.md` is generated from this command, and a CI gate
asserts the committed file byte-matches the live output — so a drift between the catalogue
and the code fails CI on the next pull request or push to `main`. If you are reading a code that is not in the file, regenerate rather than
hand-editing:

```bash
quirk errors --dump-md > docs/error-codes.md
```

### 5.1 Scan failures

- **Permission denied on a target** — confirm the QU.I.R.K. host can reach the port;
  check firewall and security-group rules. TCP-connect failures are recorded as CLOSED rows
  (detail `CLOSED: REFUSED`, `CLOSED: TIMEOUT` or `CLOSED: UNREACHABLE`) rather than crashing the scan. A
  closed port is not an assessed endpoint, so it produces no finding on the report or the dashboard.
- **Timeouts** — adjust the relevant `scan.timeouts.<scanner>_seconds` knob
  (`tls_seconds`, `ssh_seconds`, `jwt_seconds`, etc.; the `dnssec_seconds`, `saml_seconds` and
  `kerberos_seconds` knobs are read; DNSSEC and SAML are per-target deadlines and a Kerberos target
  can take up to 4 x kerberos_seconds). See
  [`docs/timeout-retry-audit.md`](timeout-retry-audit.md) for per-scanner defaults.
- **`missing_extra` advisory finding** — install the named extra
  (e.g. `pip install 'quirk-scanner[identity]'` for Kerberos). Phase 45 INSTALL-02 surfaces
  these instead of silently skipping the scanner. As of 5.18.0 (Phase 173), this signal — a
  `[QRK-INSTALL-001]` stderr advisory plus a `scan_error_category=missing_extra` finding — is
  emitted consistently across scanner families: the broker connector now checks all three of its
  optional dependencies (`sslyze`, `kafka-python`, `redis`), not just `sslyze`, and the smime/adcs
  connectors emit the signal for the first time (both previously failed silently with only a bare
  log line). If you enable a connector and see this advisory, install the named extra
  (`pip install 'quirk-scanner[motion]'` for the broker's Kafka/Redis clients,
  `'quirk-scanner[adcs]'` for smime/adcs; a missing `sslyze` means a broken install —
  it is a core dependency, so reinstall `quirk-scanner` rather than adding an extra)
  or leave the connector disabled. A core dependency that fails to import now says so in
  its skip reason, for example `boto3 failed to import (a core dependency; reinstall
  quirk-scanner)`, instead of "not installed".
- **`[QRK-CONFIG-001]` on startup — invalid `scan.ports_tls` / `scan.tls_designated_ports`
  entry** — as of 5.21.0 (Phase 189, TRIAGE-04), a port-list value that isn't a valid TCP port is
  now rejected loudly at config-load time instead of being silently ignored: a non-numeric value
  (e.g. a typo like `"84a4"`), a non-integral number such as `8444.5`, or a number outside
  1-65535 (`0`, `-1`, `70000`). Fix the offending entry named in the error message. A quoted
  digit-string such as `"8444"` is valid and behaves identically to a bare `8444`.
  If you have an older config with a quoted port value that
  never triggered this error before upgrading, re-check that scan's report: prior to Phase 189
  such a value silently never matched the TLS-designation override, so its effective scope may
  have been narrower than intended. See [`docs/configuration.md`](configuration.md) §
  "Port-list value coercion and `QRK-CONFIG-001`" for details.
- **A skipped scan phase leaves no `run_stats.timings_sec` key** — as of 5.18.0 (Phase 173), a
  phase that did not actually run (disabled connector, no targets, missing extra) omits its key
  from `run_stats.timings_sec` entirely, rather than recording a phantom near-zero duration. A
  phase that ran and legitimately found nothing still writes its key (with a real, possibly small,
  elapsed time) — the absence of a key means "did not run," not "ran fast." No consumer depends on
  a fixed key set; this is safe to rely on when auditing which phases actually executed.
- **TLS handshake errors against modern endpoints** — confirm the installed
  `cryptography` package version. Do not let `quirk-scanner[identity]`'s impacket dependency
  downgrade it (Phase 45-01 D-07); install `[identity]` in a separate environment if
  necessary.

### 5.2 Database / output

- **`output.db_path` permission error** — confirm the directory is writable. The key has no
  built-in default; the starter config sets `./quirk-output/quirk.db`.
- **Migrations** — schema migrations run automatically at start-up and are additive
  (`_ensure_columns` and `_ensure_*_table` helpers in `quirk/db.py`; one QRAMM table is rebuilt
  once to add a foreign key); deleting the database file is safe but loses scan history.
- **CBOM file generation** — every scan that reaches the reporting stage writes
  `cbom-<ts>.cdx.json` and `cbom-<ts>.cdx.xml` (a `--check-in` re-probe writes neither). The JSON
  file is validated against the CycloneDX 1.6 schema as it is written; a validation failure adds a
  coverage-gap advisory row instead of stopping the scan.
  The XML file is not validated by the scanner.
- **PDF render failure** — install `'quirk-scanner[dashboard]'` (which pulls Playwright) and run
  `playwright install chromium` once on the host.

### 5.3 Dashboard

- **Vite build errors** — only relevant when rebuilding the React SPA from source; the
  published wheel ships a built bundle at `quirk/dashboard/static/`.
- **Stale Vite cache** — delete `node_modules/.vite` under `src/dashboard/` and rebuild.
- **Port conflict on 8512** — pass `quirk serve --port <other>`. The dashboard binds
  loopback only by default.
- **CORS rejection in the browser (v5.11+)** — should no longer happen out of the box:
  `quirk serve` sets `QUIRK_DASHBOARD_PORT` to the actual bound port, and the default
  CORS allowlist (`quirk/config.py::get_cors_origins`) matches it automatically
  (Phase 147, DRAIN-03 / WR-02). If you still see a CORS error, you're likely accessing
  the dashboard through a different hostname/port than it bound to (e.g. a reverse
  proxy) — set `QUIRK_CORS_ORIGINS` explicitly. See
  [Configuration → CORS Allowlist](configuration.md#cors-allowlist-v511--phase-147-drain-03--wr-02).
- **Data not loading** — confirm a recent scan has populated `quirk.db`; the dashboard
  reads SQLite directly.
- **`quirk serve` exits at start-up with `Multiple QU.I.R.K. DBs found` — check for multiple
  candidate DBs.** `_default_db_path()` (`quirk/dashboard/api/deps.py`) checks, in order,
  `QUIRK_DB_PATH`, then whether more than one of `./quirk.db`, `./output/quirk.db`,
  `./quirk-output/quirk.db` exists. If exactly one exists it is used, and if none exists the
  dashboard falls back to `./quirk-output/quirk.db`. If **more than one** of those three paths is
  present, creating the app raises `ValueError: Multiple QU.I.R.K. DBs found at [...]; set
  QUIRK_DB_PATH explicitly`, so `quirk serve` prints that traceback and exits with status 1
  instead of starting. Fix: set `QUIRK_DB_PATH=<path-to-the-db-you-want>` before running
  `quirk serve` to disambiguate explicitly. Also worth checking: a stray 0-byte `quirk.db` left
  over from an earlier run in the working directory counts toward this conflict even though it
  holds no data — delete it if it isn't the DB you intend to serve.
- **Certificates page — Expiry column is sortable (Phase 213, v5.25 — UIFIX-01).** Click the
  Expiry column header to sort the certificate inventory ascending (soonest-expiring first); click
  again to reverse to descending. Certificates with no recorded expiry sort to the end in both
  directions. The sort key is the parsed date, not the rendered date string, so ordering is always
  chronological. See
  [Report Interpretation → Certificates Page Expiry Sorting](report-interpretation.md#28-certificates-page-expiry-sorting-phase-213-v525--uifix-01).
- **Dashboard colours now follow the active theme everywhere, including the graph pages (Phase
  213, v5.25 — UIFIX-02).** The Roadmap, CBOM Graph tab, and Exposure Map pages re-resolve their
  Cytoscape colours immediately on a theme toggle — no reload needed. The exported PDF remains
  intentionally theme-independent: it always renders in a fixed light palette regardless of the
  live dashboard's theme at export time. See
  [Report Interpretation → Dashboard Colours Follow the Active Theme](report-interpretation.md#29-dashboard-colours-follow-the-active-theme-phase-213-v525--uifix-02).
- **Appearance note (Phase 165, A11Y-03, released in 5.18.0)** — primary and accent buttons now
  render dark text instead of white, and so do the orange HIGH badges (severity tiers are
  described in [Report Interpretation](report-interpretation.md#4-severity-tiers)) on the
  Findings, Trends, Data at Rest and Identity pages and some green status badges, such as the
  Data at Rest encryption and TLS chips. Red CRITICAL and Vulnerable badges, and the green Safe
  badges in the Findings, CBOM and Certificates quantum-safety columns, kept white text. Muted
  label text is also very slightly lighter. The button and badge background colours were
  numerically unchanged — only the foreground text moved, to clear WCAG 2.1 AA contrast (teal
  buttons: 2.81:1 → 6.06:1). This is a contrast fix, not a redesign. From 5.27.0,
  the orange badges on Compare, Scan History, Hardware and Motion, and the green badges on
  Certificates and Hardware, also switched to dark text.
  Since Phase 222.1 the accent is Ink-violet (#af89f5 dark, #6933cc light) on the unchanged
  grounds, per BRAND-GUIDELINES v2; primary buttons show Ink text in dark and white text in light
  (7.39:1 and 7.13:1).
- **Accessibility gate (Phase 165, A11Y-01/A11Y-04; theme dimension added Phase 216,
  HARNESS-01)** — `npm run a11y:check` (and its `:empty`/`:loading` variants) in
  `src/dashboard/` now enforce a per-route, per-rule *count budget* rather than a selector
  snapshot: each baselined `(route, rule)` pair records a maximum node count, impact level,
  WCAG success criterion, and a written justification. The gate fails if a count goes **up**
  (new debt) — and, deliberately, also if a count goes **down** without the baseline being
  regenerated (`npm run a11y:baseline`), so a real fix always tightens the ledger instead of
  leaving a now-stale, looser number in place.
  - **The sweep now has an explicit theme dimension (216 D-01/D-02).** Every route in
    `routes.json` is swept in both themes: `npm run a11y:check:dark` / `npm run
    a11y:check:light` (and the baseline-regenerating `npm run a11y:baseline:dark` / `npm run
    a11y:baseline:light`). The unsuffixed `a11y:check` / `a11y:baseline` remain aliases for the
    `:dark` form — existing scripts and CI steps that name them keep working. The harness seeds
    the real `quirk-ui-theme` `localStorage` key before navigation (the same path the live
    application's theme provider reads), not a forced CSS class and not a `prefers-color-scheme`
    media emulation, so the sweep exercises the actual app code path.
  - **Baseline filenames now name the theme explicitly — there is no implicit default
    (216 D-02).** Every baseline file is `baseline-{slug}-{variant}-{theme}.json`, including the
    dark ones (`baseline-root-default-dark.json`, not `baseline-root-default.json`). A light
    sweep with a missing light baseline is a hard error, exactly like a missing dark baseline
    always was — it never silently falls back to reading the dark file for that route.
  - **The `empty`/`loading` fixture variants stay dark-only, on purpose (216 D-03).** Neither
    variant renders a themed badge, so a second, light-theme sweep of them would add real CI
    cost for near-zero signal. A light-theme sweep requested against `empty`/`loading` is
    **refused loudly** (the harness exits non-zero before starting the preview server or
    browser) rather than silently skipped or silently run against the wrong theme.
  - **The `empty`/`loading` legs now measure what their names say (Phase 221, HARNESS-03).**
    Until Phase 221, on Linux CI every sweep after the first silently measured the first
    sweep's preview server, so the empty and loading baselines actually held default-variant
    numbers. The harness now refuses to run if port 4173 already answers, starts its own
    `vite preview --strictPort`, confirms the server's identity through a `/__a11y-variant`
    endpoint (a server reporting the wrong variant fails the sweep), and stops the whole
    server process group afterwards, asserting the port is free. Under `empty`, each route's
    declared per-endpoint markers (`variantMarkers` in `routes.json`) must be **absent**.
    Under `loading`, the fixture holds the requests open, the harness waits for the skeleton
    (`.animate-pulse` or a route's `loadingSelector`), and the markers must again be absent.
    A leg that renders default content therefore fails loudly instead of passing vacuously.
    Every fixture endpoint carries an explicit empty and loading decision in
    `tests/a11y/fixture-handlers.mjs`, enforced by `variant-contract.test.ts`.
  - **What is deliberately not measured is a named row, not silence (Phase 221).**
    `src/dashboard/tests/a11y/UNMEASURED-EXCLUSIONS.md` is hand-maintained, but
    `unmeasured-exclusions.test.ts` derives the set of required rows from source at run time,
    so a blind spot is either swept or listed with a reason, an owner (a `999.NNN` backlog
    item) and a date. The `/scans` and `/sensors` routes joined the sweep in Phase 221; the
    `/scans` loading leg is a recorded exclusion (UX-12) because `/api/scans` doubles as the
    auth probe and cannot be held open without blanking the shell.
  - **Per-entry count tolerance (Phase 216, HARNESS-03).** Tolerance is **opt-in and
    per-entry**, via a two-element `countRange: [floor, ceiling]` on a baseline entry. An entry
    with no `countRange` keeps today's exact-integer semantics unchanged — this is the default
    for all baselined rules. The existing stale-entry ratchet still fires against the range's
    **lower bound**, so a `countRange` is not a one-way ratchet that only ever loosens: a live
    count below the declared floor still fails as "Baseline is stale," exactly as an exact-count
    entry would. The only range ever declared — `data-at-rest`'s `scrollable-region-focusable`
    entry, absorbing a real macOS-vs-Linux render disagreement — was **retired** in Phase 219
    (KBD-01): once
    `components/ui/table.tsx` gained conditional `tabIndex`/`role` (applied only while the
    wrapper actually overflows), the rule's render-dependence vanished and it dropped out of
    every baseline entirely in CI run `36795176372`. No committed baseline currently declares a
    `countRange`. The mechanism itself is not retired — it remains available, opt-in, for a
    future entry that is genuinely render-dependent; it simply has no live user today. A
    `countRange` is hand-added once to a baseline entry and is then carried forward automatically
    across every later CI regeneration — declaring one is **not** the "hand-patching a baseline count" the
    next bullet forbids; it declares a bound in advance, it does not edit an already-observed
    count after the fact.
- **Regenerating a11y baselines — the sanctioned procedure (Phase 185, D-03).** Baselines
  **must** be generated on a Linux CI runner, not a contributor's local machine. Font metrics,
  overflow behavior, and other render-time properties differ enough between macOS and Linux that
  a rule which never fires locally can fire on Linux, and vice versa — the `data-at-rest`
  baselines were bumped by hand in September 2026 with commit messages reading
  "macOS-generated, Linux-enforced". To regenerate:
  1. Dispatch the permanent `a11y-regenerate-baselines` job in
     `.github/workflows/dashboard-quality.yml` (`workflow_dispatch`, runs on `ubuntu-latest`):
     `gh workflow run dashboard-quality.yml --ref <branch>`. `workflow_dispatch` works from any
     branch that contains the workflow file — you do not need to be on `main`.
  2. Once the run completes, download its artifact:
     `gh run download <run-id> --name a11y-baselines-<run-id>`. The artifact now contains
     **per-theme** `baseline-*-dark.json` / `baseline-*-light.json` files, plus the regenerated
     `ACCEPTED-VIOLATIONS.md` — **both must be committed together**, since `ACCEPTED-VIOLATIONS.md`
     is a rendering of the baseline JSON: if only one is updated the two disagree, and the
     `accepted-violations-freshness` test in the Dashboard Quality `Test` step fails.
     As of Phase 216, `ACCEPTED-VIOLATIONS.md` is produced by `npm run a11y:ledger` — a
     browser-free command that re-renders the ledger straight from the committed baseline JSON on
     disk (no preview server, no Chrome launch, ~0.2s). CI runs `a11y:ledger` itself as the final
     step of `a11y-regenerate-baselines`, after all `a11y:baseline*` steps and before the artifact
     upload, so the downloaded artifact already reflects every theme that run produced. You can
     also run `npm run a11y:ledger` locally at any time to re-check the committed ledger against
     the committed baselines without launching a browser.
  3. If you are onboarding a brand-new route, its `routes.json` entry and its baseline files
     **must land in the same commit**. A `routes.json` entry with no matching baseline file is a
     hard, by-design CI error (`missing baseline file`), not a soft warning — this is intentional,
     so a route can never silently ship unswept.
- **The sanctioned response to a gate failure (Phase 185, D-10).** When `Axe + Console Gate`
  goes red on a PR: (1) dispatch `a11y-regenerate-baselines` per the procedure above; (2) download
  the artifact; (3) review **every** changed `(route, rule)` count — an increase requires a
  written per-entry triage naming the rule, the route, and why it is accepted (justified in the
  ledger) or being fixed; a decrease may be committed freely; (4) commit the reviewed baselines
  and ledger together. **Hand-patching a baseline count locally, without going through this
  procedure, is NOT sanctioned.** This is not a stylistic preference — Phase 177 fixed three
  `data-at-rest` counts by hand (default, empty and loading baselines, 2026-09-02) without
  regenerating on Linux CI, and Phase 185 (2026-09-06) had to add the regeneration job to close
  that gap. Hand-patching a count quiets
  the gate without ever establishing whether the change was a genuine environment artifact or a
  real regression slipping through — treat any future local count edit the same way: as a defect
  to be replaced with the CI-regeneration procedure above, not a shortcut to repeat.
- **CI pins Chrome; local runs deliberately do not (Phase 185, D-06/D-07/D-08/D-09; amended
  Phase 216, HARNESS-03).** All three `browser-actions/setup-chrome` usages in
  `dashboard-quality.yml` (`a11y`, `a11y-regenerate-baselines`, `e2e-smoke`) pin a concrete
  version (`chrome-version: '152.0.7977.82'` as of this writing), guarded by
  `src/dashboard/tests/a11y/pinned-deps.test.ts` so the three occurrences can never drift apart or
  regress to a floating channel name (`stable`/`beta`/`dev`/`latest`). Local `a11y:check` runs
  intentionally do **not** pin — `run-a11y.mjs` launches Puppeteer's `channel: 'chrome'`, whatever
  is locally installed — so a local a11y result is **diagnostic-only** and must not decide a
  committed baseline; only the pinned, CI-run result should. This is a procedure, not a guard:
  `npm run a11y:baseline` still writes baseline files on a local machine. **Amendment:** the pin makes
  comparison sound **between CI runs** — it does not, and was never claimed to, make a local
  macOS run agree with a Linux CI run for a genuinely render-dependent count. The one entry that
  needed such a range — `data-at-rest`'s `scrollable-region-focusable` — was retired in Phase 219
  (KBD-01), so no committed baseline relies on a `countRange` today; the pin's rationale is
  unchanged, this just states its actual scope rather than an implied broader one.
  - **Why the exact pin needs no scheduled staleness check.** The exact pin resolves against the
    **Chrome for Testing** archive
    (`storage.googleapis.com/chrome-for-testing-public/152.0.7977.82/...`), whose
    `known-good-versions.json` lists the versions for which all assets are available for download
    (152.0.7977.82 is listed). A versioned download is a more durable pin than a floating channel
    name, so no `last_verified`-style staleness gate was added for it.
  - **Recovery if the pinned build ever becomes unfetchable.** `pinned-deps.test.ts` can only
    detect "never floats to `stable`" and "all three occurrences agree" — it cannot detect an
    exact pin that CfT has stopped serving. If `setup-chrome` fails to acquire the pinned build in
    CI: (1) on a branch, temporarily set the regeneration job's `chrome-version` to `stable` (the
    job takes no input for it) and dispatch the workflow; (2) read the
    resolved version from that run's "Record resolved Chrome version" step; (3) re-pin all three
    occurrences in `dashboard-quality.yml` to the newly resolved version; (4) regenerate baselines
    under the new pin per the D-03 procedure above; (5) triage any count changes per the D-10
    increase-triage rule.

### 5.3.1 UAT corpus integrity gate

`tests/test_uat_zero_undispositioned_gate.py` fails the build the moment any case in
`docs/UAT-SERIES.md` (the UAT gating document) has an all-unchecked `**Result:**`
line — it rides the existing `Linux Full Suite` CI job rather than a pre-commit hook, so it
cannot be bypassed with `--no-verify`. If you add a new UAT case, give it a real disposition
(PASS/FAIL, or a checked SKIP with a `DEFERRED — covered by <test-node>` or `GAP — no substitute
coverage` annotation) before committing. Full rationale and worked fix instructions are in the
gate test's own module docstring.

### 5.4 Connector gotchas

For per-connector authentication and IAM-permission issues, see the dedicated connector
docs: [`docs/connectors/aws.md`](connectors/aws.md),
[`docs/connectors/azure.md`](connectors/azure.md),
[`docs/connectors/docker.md`](connectors/docker.md),
[`docs/connectors/git.md`](connectors/git.md).

---

### sslyze versions and the built-in fallback

QUIRK supports sslyze 6.2 and later and the 7.x line (`sslyze>=6.2,<8`). On sslyze 7 the TLS
scanner also records the server's supported groups, including post-quantum hybrids such as
`X25519MLKEM768`, in the endpoint's `supported_groups` evidence. That evidence is stored only: it
does not change the score in 5.30. The classical curve list reads the same on 6.x and 7.x. The
separate PQC-hybrid probe still runs on every install, because the sslyze 6.x line cannot handshake a
hybrid-only endpoint.

If sslyze raises an internal error for an endpoint (not a refused connection or a timeout), the TLS,
email and broker scanners fall back to their built-in check instead of dropping the endpoint. The
reason is written to the endpoint's `sslyze_fallback` field, and the scan prints one WARNING line per
scanner family and scan, for example:

```
sslyze API error on 3 of 40 TLS endpoints (AttributeError); they were scanned with the built-in check instead. Reinstall quirk-scanner or report this.
```

What to do: re-resolve the environment by re-running the full install command (`pip install -U
quirk-scanner`, or `pip install -e ".[all]"` for a checkout) and confirm with `pip check`; if the
WARNING persists, report the exception class names it lists. The full field reference is in
`docs/report-interpretation.md`.


## 6. Per-Scanner Reference

Each scanner runs inside `run_scan.py` and, apart from the hardware, SNMP and OT/ICS
fingerprinting scanners, records its results as rows in the same `crypto_endpoints` SQLite table
(those fingerprinting scanners write advisory rows to a separate `hardware_devices` table).
Cloud and infra connectors with dedicated docs link out; protocol scanners that lack a
connector doc get a short inline subsection below the table. Every scanner in the
product has a row in the table: the identity, OT/ICS, API and hardware scanners follow
the connector rows.

### 6.1 Compact reference table

| Scanner | Scans | Config flag(s) | Optional deps | Sample finding |
|---------|-------|----------------|---------------|----------------|
| Discovery | TCP port discovery before fingerprinting: nmap by default in the dashboard (its default Top 1000 scope forces nmap) and in the interactive wizard; built-in by default for a `--config` run unless `--discovery nmap` | `--discovery builtin\|nmap`, `--targets-file`, `targets.cidrs` | `nmap` binary (only when nmap discovery runs) | — |
| TLS | TLS handshake, cert chain, ciphers, key sizes | `scan.ports_tls`, `scan.tls_designated_ports`, `scan.include_sni`, `timeouts.tls_seconds` | `sslyze` (core) | "TLS certificate expired" |
| SSH | SSH banner + KEX/host-key/cipher audit | `timeouts.ssh_seconds` | `ssh-audit` | "SSH quantum planning advisory" |
| JWT/API | JWKS key discovery (algorithm and key size per key) at each base URL | `connectors.enable_jwt`, `jwt_targets`, `timeouts.jwt_seconds` | (none, core) | `JWKS fetched with TLS certificate verification disabled` HIGH finding when `allow_insecure_jwks` is on |
| Container | Crypto libraries in Docker images via Syft SBOM | `connectors.enable_container`, `container_targets` | `syft` binary | "Container image uses quantum-vulnerable crypto library" |
| Source code | semgrep with the bundled offline crypto ruleset (`quirk/scanner/rules/crypto`) on local repository directories; with Semgrep missing the phase is skipped with reason `missing-binary` and the domain reads Not assessed; see [`docs/connectors/git.md`](connectors/git.md) | `connectors.enable_source`, `source_targets` | `semgrep` | (semgrep rule id plus `file:line`) |
| DNSSEC | DNSKEY / DS records | `connectors.enable_dnssec`, `dnssec_targets`, `timeouts.dnssec_seconds` | (none, core: `dnspython`) | `ds-chain-broken`, `sha1-ds-digest` |
| Kerberos | KDC enctype enumeration (port 88) | `connectors.enable_kerberos`, `kerberos_targets`, `kerberos_probe_principal`, `timeouts.kerberos_seconds` | `quirk-scanner[identity]` (`impacket`) | (DES / RC4 / AES-128 etype findings) |
| SAML | SAML IdP metadata: signing certificates and SHA-1 algorithm URIs | `connectors.enable_saml`, `saml_targets`, `timeouts.saml_seconds` | (none, core: `lxml`) | "SHA-1 algorithm URI detected in SAML metadata" |
| Email | 7-port email TLS probe (SMTP/IMAP/POP3 ± STARTTLS) | `connectors.enable_email`, `timeouts.email_seconds` | `sslyze` (core) | "STARTTLS downgrade risk on SMTP" |
| Broker | Kafka / AMQP / Redis / Azure Service Bus / SQS | `connectors.enable_broker`, `connectors.broker_targets`, `broker_azure_namespaces`, `broker_sqs_regions`, `timeouts.broker_seconds` | `sslyze` (core) + `quirk-scanner[motion]` | "Plaintext Kafka listener detected" (only when the port answers a Kafka ApiVersions request) |
| AWS | ACM certs, KMS keys, CloudFront, ELB, RDS encryption at rest | `connectors.enable_aws`, `aws_region`, `aws_profile` | `boto3` (core) | (KMS / cert findings) — see [`docs/connectors/aws.md`](connectors/aws.md) |
| Azure | Key Vault keys, App Gateway TLS policies | `connectors.enable_azure`, `azure_subscription_id`, `azure_keyvault_urls` | (none, core) | — see [`docs/connectors/azure.md`](connectors/azure.md) |
| GCP | Cloud KMS, Cloud SQL TLS enforcement, GCS bucket encryption | `connectors.enable_gcp`, `gcp_project_id` | `quirk-scanner[cloud]` | [connector-field-reference.md](connector-field-reference.md#kubernetes--enable_k8s--gcp--enable_gcp) |
| Database | Postgres / MySQL server SSL enforcement | `connectors.enable_db`, `pg_targets`, `mysql_targets`, `pg_scanner_user`/`pg_scanner_password`, `pg_scanner_database` (New Scan form: "PostgreSQL Database"; blank uses `postgres`), `mysql_scanner_user`/`mysql_scanner_password` | `quirk-scanner[db]` | [connector-field-reference.md](connector-field-reference.md#database--enable_db) |
| Object storage | S3 bucket encryption + Azure Blob encryption | `connectors.enable_s3`, `enable_blob` | `boto3` (core) for S3; `quirk-scanner[cloud]` for Blob | [connector-field-reference.md](connector-field-reference.md#object-storage--enable_s3--enable_aws) |
| Kubernetes | EKS/GKE/AKS encryption + secret type enumeration | `connectors.enable_k8s`, `k8s_provider`, `k8s_cluster_name`, `k8s_kubeconfig`, `k8s_context` | `quirk-scanner[cloud]` | [connector-field-reference.md](connector-field-reference.md#kubernetes--enable_k8s--gcp--enable_gcp) |
| Vault | Transit keys + PKI + auth methods | `connectors.enable_vault`, `vault_addr`, `vault_token`, `vault_transit_mount` | `quirk-scanner[cloud]` (`hvac`) | [connector-field-reference.md](connector-field-reference.md#hashicorp-vault--enable_vault) |
| Docker (image SBOM) | (uses container scanner) | (see Container row) | `syft` | [`docs/connectors/docker.md`](connectors/docker.md) |
| Git (semgrep) | (uses source scanner and its bundled offline ruleset) | (see Source row) | `semgrep` | [`docs/connectors/git.md`](connectors/git.md) |
| PQC probe | Negotiates `X25519MLKEM768` against every TLS target (post-quantum hybrid key exchange) | none: runs with the TLS phase | host `openssl` with ML-KEM support (advisory fallback without it) | `pqc-hybrid-detected` |
| S/MIME | S/MIME signing certificates in AD `userCertificate` / `userSMIMECertificate` over anonymous LDAP | `connectors.enable_smime`, `smime_targets`, `smime_search_base`, `smime_timeout` | `quirk-scanner[adcs]` (`ldap3`) | (weak-signing-alg / weak-rsa-key / expired certificate rows, protocol `SMIME`) |
| AD CS | Read-only LDAP enumeration of AD CS certificate authorities and templates (ESC1, ESC2, ESC3 and the Subordinate CA EKU signal for ESC6) | `connectors.enable_adcs`, `adcs_targets`, `adcs_search_base`, `adcs_user`, `adcs_password` or `QUIRK_ADCS_PASSWORD`, `adcs_ca_file`, `security.allow_insecure_adcs_password`, `adcs_timeout` | `quirk-scanner[adcs]` (`ldap3`) | `coverage-gap\|ESC4\|reason=not-ldap-observable` |
| Code signing | Code-signing certificates (CodeSigning EKU) from LDAP `userCertificate` and from the leaf certificates the TLS phase captured | `--inventory-code-signing`, `connectors.codesign_targets`, `codesign_search_base`, `codesign_timeout` | `quirk-scanner[adcs]` (`ldap3`) | (HIGH for SHA-1, RSA < 2048, EC < 256, or expired; protocol `CODE_SIGNING`) |
| OpenAPI spec | Security schemes, plaintext `http://` servers and unauthenticated paths in a local or in-scope OpenAPI/Swagger spec | `--openapi-spec FILE_OR_URL` | `quirk-scanner[api]` | `plaintext_server` |
| REST fuzzing | Active crypto-posture fuzzing of the API described by the spec (TLS downgrade, weak ciphers, HSTS, JWT alg confusion) | `--openapi-spec` plus `--fuzz`, `--fuzz-jwt-alg-confusion`, `--fuzz-budget`; see [§3.2](#32-active-rest-fuzzing---fuzz--interactive-only-by-design) | `quirk-scanner[api]` | `tls_downgrade_accepted` |
| Hardware fingerprint | Vendor, model, firmware and CNSA 2.0 tier of SSH-reachable devices (SSH banner, HTTP management interface) | none: runs in the SSH phase; see [§9](#9-hardware-scanning) | (none, core) | (advisory device row; no score impact) |
| SNMP | sysDescr / sysName / sysObjectID device fingerprinting (SNMPv2c; SNMPv3 per host) | `--enable-snmp`, `connectors.enable_snmp`, `snmp_community`, `snmp_v3_credentials`; see [§9.1](#91-enable-snmp-scanning) | `quirk-scanner[hw]` | (advisory device row) |
| Modbus / BACnet | One read-only Modbus FC 43/14 exchange, or one BACnet Who-Is plus ReadProperty requests for model name and firmware revision, per host (OT/ICS) | `--enable-modbus`, `--enable-bacnet`, `connectors.enable_modbus`, `enable_bacnet`, `enable_recurring_otics`; see [§9.4](#94-otics-fingerprinting-modbus--bacnet-phase-141) and [§12](#12-otics-recurring-scan-safety) | `quirk-scanner[hw]` | (advisory device row) |

### 6.2 Protocol scanner details

#### TLS scanner

With built-in discovery it fingerprints every `(host, port)` pair built from the targets and
`scan.ports_tls` (plus port 502 when Modbus is enabled). When nmap discovery runs, it fingerprints only
the open pairs nmap found, and nmap's port list goes beyond `scan.ports_tls` (it adds 22, 80, 8080
and 8000, or uses the top 1000 or all ports for those scopes). In both cases
the ports that answer TLS get a full handshake via `sslyze`, and the scanner reads the
received certificate chain and whether it verifies. Findings include expired and
soon-to-expire certificates, self-signed certificates, certificates from an untrusted
CA, undersized or quantum-vulnerable RSA and ECDSA keys, legacy TLS versions (1.0 and
1.1), and legacy cipher suites. Activated by the core install — no extra required.

Severity tiers on the report and the dashboard (Phase 236): "Only legacy TLS versions offered (no TLS 1.2+)"
is HIGH when the endpoint's highest offered version is TLS 1.1 or older (including SSLv2/SSLv3-only
servers); "Legacy TLS versions allowed (TLS 1.0/1.1)" is the narrower LOW tier, used only when TLS 1.2+ is
offered alongside (the dashboard shows it as "Legacy TLS versions offered alongside TLS 1.2+").
"Weak TLS cipher suites accepted" is a separate HIGH when RC4, 3DES, NULL, EXPORT or MD5 suites are
accepted. An ECDSA certificate key under 256 bits is HIGH on both the dashboard and the report.
Container crypto-library findings (end-of-life OpenSSL, outdated Python `cryptography`) now appear on the
dashboard Findings page, one row per package. The scheduled-scan drift notification (Slack and other
channels) now computes its score the way the Trends page does, so the two numbers agree. Kerberos weak
encryption types and DNSSEC findings are now derived by one shared evaluator, so the report and the
dashboard list and score them the same way.

#### SSH scanner

Runs `ssh-audit` against each target to enumerate KEX algorithms, host-key types, and
cipher/MAC suites, taking the SSH banner from its output (without `ssh-audit` it grabs the raw
banner instead; see below). An SSH endpoint scanned without an error gets an INFO
"SSH quantum planning advisory" only when the key exchange it offers is classical only. A server
that also offers a hybrid post-quantum key exchange gets no advisory: OpenSSH has offered
`mlkem768x25519-sha256` since 9.9 and uses it by default since 10.0. The host key does not affect
the advisory. The CBOM classifier assigns each algorithm a NIST
quantum security level (0 for the classical KEX and signature algorithms) and a classical
strength (e.g. `diffie-hellman-group1-sha1` 80 bits, `ssh-rsa` 112 bits). The per-algorithm
detail requires the `ssh-audit` binary on `PATH`.

**Optional prerequisite — `ssh-audit`:** the SSH scanner's per-algorithm classification
(KEX, host-key, MAC breakdown) depends on the external `ssh-audit` binary
(`quirk/scanner/ssh_scanner.py`, `shutil.which("ssh-audit")`). It is not a `quirk-scanner`
dependency and is not installed by any `pip install quirk-scanner[...]` extra — install it
separately:

```bash
pip install ssh-audit
```

If `ssh-audit` is not on `PATH`, the scanner does not fail — it silently falls back to a raw
SSH banner grab. The key exchange is then not observed, so each such endpoint keeps a single generic
"SSH quantum planning advisory" INFO finding, whose text says the key exchange was not observed,
with no per-algorithm KEX/host-key/MAC breakdown or per-algorithm NIST quantum level. Install
`ssh-audit` before scanning if you need that detail.

> **If you scanned SSH hosts with a release before 2026-08-31 (PyPI 5.15.0 or earlier; fixed in
> 5.18.0), check the SSH detail of any host on a non-standard port.** Those releases passed the
> port to `ssh-audit` as a separate argument instead of as `host:port`. With `ssh-audit` 3.3.0
> that extra argument is ignored and port 22 is audited, so a service on port 22 was recorded
> correctly. A service on any other port got the algorithms of the same host's port 22 when that
> port runs SSH, and otherwise fell back to the banner grab with no per-algorithm data. Re-scan
> any SSH hosts on non-standard ports that you need per-algorithm inventory for.

Note that `ssh-audit` must be on the `PATH` of the process running the scan. If QU.I.R.K. is
installed in a virtualenv and you invoke it via an absolute interpreter path
(`/path/to/.venv/bin/python -m ...`) without activating the environment, the venv's `bin/`
directory is *not* added to `PATH` and `shutil.which("ssh-audit")` will not find it. Activate
the environment, or ensure the directory containing `ssh-audit` is on `PATH`.

#### JWT/API scanner

Iterates over `jwt_targets` (API base URLs), probes `/.well-known/jwks.json`,
`/oauth/jwks` and the OIDC discovery document in that order, stopping at the first that
returns keys, and emits one `JWT` endpoint per key with the key's algorithm and, for RSA
and EC keys, its size. Gated by `connectors.enable_jwt`.

From 5.29 (Phase 238) a target counts as answered only when it returned a JWKS (a JSON object
with a `keys` list, which may be empty), or an OIDC discovery document whose `jwks_uri` yields one.
A target that answers 401 or 403 when no `--auth-*` credential is configured reads
`missing-credentials` (with a credential configured it reads `auth-failed`); a `jwks_uri` on the
target's own origin that answers 401 or 403 is treated the same way. Anything else (an HTTP error,
an HTML page, JSON without a `keys` list) reads `unexpected-response` with a detail such as
`HTTP 404` or `not a JWKS (no keys array)`: check that the URL is the API base URL that publishes
the JWKS. Each published key is checked for `alg: none`, published private or symmetric key
material, an HMAC algorithm and an RSA key under 2048 bits; see §3.1.9. An `oct` key's size is
recorded from its key length, and the JWT scan record keeps only the key metadata it needs.

**Security note — `allow_insecure_jwks`:** By default the JWT scanner verifies TLS
certificates when fetching JWKS endpoints (`security.allow_insecure_jwks: false`). Set
`security.allow_insecure_jwks: true` (or pass `--allow-insecure-jwks`) only when scanning
internal or dev endpoints that use self-signed or expired certificates. It is a
`security:` key, not a `connectors:` key. When this flag is enabled:

- TLS certificate verification is disabled for JWKS fetches only (other scan phases
  are unaffected).
- A `HIGH`-severity `ADVISORY` endpoint row (`ADVISORY_JWKS_VERIFY_DISABLED`, recorded as
  `JWKS/verify-disabled`) is stored for every JWKS URL fetched.
- Each of those URLs also appears as a `HIGH` finding titled `JWKS fetched with TLS
  certificate verification disabled`, on the CLI report and on the dashboard Findings
  page. It is counted in the findings totals but does not change the readiness score.
- The HTML report's Endpoint Inventory shows the row only as an `ADVISORY` row for the
  JWKS URL, without the label or the severity.
- QUIRK remains a passive inventory tool — it does not rely on JWKS key material for
  any authentication decision, so a MITM on the JWKS URI cannot escalate privileges.
  The threat model accepts this for controlled assessment environments.

See the `security:` block reference in `docs/configuration.md` for the full
`allow_insecure_jwks` config key reference.

#### Container scanner

For each entry in `container_targets`, generates a Syft SBOM of the named image, pulled from its registry (entries must be plain registry references, `host/repository:tag`), and
keeps the packages whose names are on a fixed crypto-library allowlist (OpenSSL and
its `libssl`/`libcrypto` packages, mbedTLS, wolfSSL, GnuTLS, NSS, libgcrypt, Botan, and
the Python `cryptography`, `pyopenssl`, `pycryptodome`, `bcrypt` and `pynacl`
packages). Emits "Container image uses quantum-vulnerable crypto library (name@version)"
findings. Requires `syft` on `PATH` and `connectors.enable_container=true`.

#### Source-code scanner

Source scanning runs semgrep against each directory in `source_targets` with the crypto
ruleset bundled in the package (`quirk/scanner/rules/crypto`). It needs no network: semgrep is
invoked with `--metrics=off --disable-version-check` and never downloads a rule pack. The
ruleset covers Python, Go and Java and these families: weak hash, DES/3DES/RC4, ECB mode,
weak RSA key size, hard-coded key, non-cryptographic random and legacy TLS. QUIRK is tested
with semgrep 1.187.0; install it with `pip install semgrep`, or with `pipx install semgrep`
so that it lives in its own environment.

Targets are local directories only; URLs are refused. A URL-shaped entry is rejected with an
`invalid_input` row reading "URLs are not supported; clone the repository and list the local
directory in source_targets". Clone the repository first and list the clone. A path that is
missing or contains `..` or shell metacharacters is rejected the same way. Target values are
handled like every other connector's.

Things to know when reading the results:

- semgrep scans only git-tracked files inside a git repository, and it honours `.gitignore`,
  `.semgrepignore` and its own 1 MB file limit. Untracked or ignored files are not scanned.
- semgrep writes its own state under `~/.semgrep` on the scanning host.
- The random and hard-coded-key rules are heuristics and can match code that is not
  security-sensitive. Review the `file:line` before acting on a finding.
- A target that produced only error entries counts as a failed target. If every target
  failed, Scan Coverage reads `skipped: failed`; if only some did, the phase reads `ran` with
  partial failures. A semgrep that cannot load the bundled ruleset (exit 7) also fails the
  phase.
- Source rows feed the CBOM algorithm list and Scan Coverage; they are not report findings
  tables entries. Each row carries the bundled rule id and `file:line`.

Requires `semgrep` on `PATH` and `connectors.enable_source=true`.

#### DNSSEC scanner

Resolves DNSKEY and DS records for each domain in `dnssec_targets` and classifies the
signing algorithms (RSASHA1, RSASHA256, ECDSAP256SHA256, ED25519, etc.) against RFC
8624 / RFC 9905 severities. Reports unsigned zones (`unsigned-zone`), NSEC exposure
(`nsec-exposure`), a DS record that matches no DNSKEY (`ds-chain-broken`), and SHA-1 DS
digests (`sha1-ds-digest`). Requires no extra — `dnspython` is a core dependency.

A zone is unsigned only when its authoritative nameservers answer the DNSKEY query with
NOERROR and no DNSKEY record, and that answer must carry the authoritative-answer (AA) flag.
This holds with or without `connectors.dnssec_resolver`: a configured resolver only locates the
zone's nameservers, and the DNSKEY query still goes to them. The one exception is a zone that has
NS records but none of whose nameserver names resolves to an address: the scanner then asks the
configured resolver itself and trusts its answer without AA, since a recursive resolver never
sets it. A name with no NS records (for example `www.example.com`) is not a zone and gives no
row.

The scanner asks every distinct address of the zone's nameservers, not only the first one that
answers. Nameserver names are resolved to IPv4 addresses (A records). A server that is silent,
answers SERVFAIL, REFUSED or NXDOMAIN, or answers NOERROR without AA (a referral or a lame
server) has given no authoritative answer. If any authoritative answer carries a DNSKEY, the zone
is signed, and the keys of all such answers are listed together. The zone is unsigned only when
every authoritative answer lacks a DNSKEY. The result does not depend on nameserver order. If
nameservers disagree (one signed, one not, or different keys), the scanner logs it and stores it
with the row; the disagreement is not a finding by itself. A DNSKEY answer that holds no usable
key is neither signed nor unsigned: it never outvotes a valid answer, and a zone whose only
answers are of that kind is a target that did not answer, not a clean one. Only when no nameserver
answers authoritatively is the zone a target that did not answer: it produces no `unsigned-zone`
row and no "DNSSEC: NONE" finding. When another zone in `dnssec_targets` answered, the failing zone gets one error row
(it counts as one scan error and can lower confidence); when no zone answered, the DNSSEC
phase is skipped with reason `unexpected-response`. Rows stored by earlier scans keep their
finding until the zone is scanned again.

Finding the nameservers can fail on a validating resolver, which answers SERVFAIL for exactly the
zones whose chain of trust is broken. So the lookups of nameserver names and addresses set the DNS
checking-disabled flag: always toward `dnssec_resolver`, and on the system resolver as one retry
after it refused. That lookup only finds addresses. The zone's own nameservers are what is judged,
so a zone a validating resolver refuses is still assessed.

DS records are read from the parent zone, never from the zone itself. The scanner walks up the
name until an ancestor has nameservers (for `example.com`, the `com` servers), finds that zone's
nameservers the same way as the zone's own, and asks them in turn for the DS records until one
answers authoritatively. An authoritative empty answer, or NXDOMAIN, means there is no DS at the
parent; no row is made for that. A server that answers as the zone itself, not as its parent, is
skipped. A DS record served by the zone itself is ignored. There is no fallback to a recursive
resolver, so if no parent nameserver answers authoritatively, the DS check is not completed (see
below). The one exception: when `dnssec_resolver` is set and none of the parent's nameserver names
resolves to an address, the scanner asks the configured resolver itself, as it does for the zone,
so that DS answer can come from the resolver and is accepted without AA.

This means the scanner contacts more than the zone's own nameservers. For each signed zone it
sends one DS query to the parent zone's nameservers, one at a time and stopping at the first
authoritative answer, so the parent's servers (the TLD's, for a public zone) see one query from
the scanning host. When `dnssec_resolver` is set, the resolver finds the parent's nameservers and
those nameservers are queried on the resolver's port (for the lab, 15353). An unsigned zone gets
no DS query at all and stays HIGH "DNSSEC: NONE", even when its parent publishes a DS record.

The chain is judged for each nameserver on its own, never on the combined keys, because a
validating resolver sees one server's keys. When DS records were read, the zone gets the HIGH
"DNSSEC: DS MISMATCH" finding if any signed nameserver's own keys match none of the DS key tags,
or if one nameserver answered unsigned while another is signed. When only some nameservers fail,
the finding has its own text, "Some of this zone's nameservers break the DNSSEC chain of trust",
and names them, and its advice is to bring those nameservers in line with the zone's current
signed copy and to leave the DS records unchanged unless a key rollover is in progress or the zone
is signed by more than one DNS provider (normally the DS is right and the named servers are stale,
so changing the DS would break the servers that work; with several signing providers each one's key
needs its own DS record).
When every nameserver fails, the text stays "DS record key tag does not match any DNSKEY" and the
advice is to verify the DS records. A SHA-1 DS digest is reported even when a SHA-256 DS sits
beside it. The scanner compares key tags only. It does not check the signatures, does not
recompute the DS digest and does not validate the chain up to the root, so a clean result here
is not a statement that a validating resolver would accept the zone.

A DS check or NSEC check that gets no answer is not the same as a record that is absent. If a DS
or NSEC query times out, errors, returns an error code or a non-authoritative answer, the scanner
stores the check as not completed and adds one row for the zone, which reads as the INFO finding
"DNSSEC checks not completed" and names the check or checks that were lost. That row counts as one
scan error and can lower confidence, and it stops a scan from marking earlier findings for the
same zone as resolved. The absence of a DS or NSEC finding on such a zone is not a clean result:
re-scan once the parent zone's or the zone's nameservers answer.

The DNSKEY check can be incomplete in a different way. It asks every nameserver of the zone, and
the zone is judged from the ones that answered. If another nameserver answered but one did not
give a usable authoritative answer (it was silent, answered SERVFAIL or REFUSED, answered without
the authoritative flag, returned a DNSKEY set with no usable key, or was never asked because the
time ran out), or the address of a nameserver name could not be looked up (a timeout or an error),
the zone gets the same "DNSSEC checks not completed" row, on signed and unsigned zones alike. Its
description says some of the zone's nameservers were not heard and names them (cleaned and cut to
a fixed length), because a weak key, a broken DS chain or DNSSEC signing served only by them was
not examined. This stops a scan in which one nameserver stopped answering from marking an earlier
RSASHA1 or DS MISMATCH finding as resolved. A nameserver name that answers NXDOMAIN or has no
IPv4 address is a stable state, not an error: it is stored in `dnssec_scan_json`
(`ns_no_address`) and raises nothing. Servers that did answer and disagree with each other are
still only recorded, never a finding.

The DNSSEC timeout (`scan.timeouts.dnssec_seconds`, default 10 s) is one deadline for the whole
zone, and each stage has its own share of it. Finding the nameservers and asking for the DNSKEY
records end by 60% of the deadline (name lookup may use up to half of that), and the nameservers
share that time equally, so with many nameservers and a low timeout each gets a short slice. The
trade-off: a single slow nameserver gets at most 60% of the timeout (6 s of 10 s) for its DNSKEY
answer, less the time its name lookup took. The NSEC probe gets half of the time left after that,
with up to two tries (the first signed server, then the next) of equal length. The DS check gets
everything that is left; finding the parent's nameservers may use up to half of it, and each
parent nameserver is asked with the time left divided by the number still to ask, but by no more
than three, so a TLD's 13 servers still leave each one a usable slice.

A system-resolver lookup asks the resolvers in `/etc/resolv.conf` one at a time, each with its own
share of the lookup's time, so a dead first resolver does not use up the time of the working second
one. The resolver that answered is asked first for the rest of the zone. A resolver that refuses
the lookup, as a validating one does for a zone with a broken chain, is asked again at once with
checking disabled, also when another resolver is dead.

The same row also covers a DNSKEY record that cannot be used beside usable ones: the readable keys
are assessed and the row says that not every key could be read. The recommendation follows the
cause: the nameservers when one did not answer, the scanner's DNS resolver when a nameserver name
could not be looked up, the DNSKEY records when one could not be read, and
`scan.timeouts.dnssec_seconds` when the check ran out of time.

#### Kerberos scanner

Sends an unauthenticated AS-REQ to KDC port 88 on each entry in `kerberos_targets`
(over TCP, falling back to UDP if the TCP probe fails) and reads the supported encryption types
(`aes256-cts-hmac-sha1-96`, `aes128-cts-hmac-sha1-96`, `des-cbc-md5`, etc.). DES
enctypes are CRITICAL and `rc4-hmac` is HIGH. Both AES enctypes (`aes128-cts-hmac-sha1-96` and
`aes256-cts-hmac-sha1-96`) are safe and raise no finding. Each weak etype is one finding on the
report and on the dashboard. Requires `quirk-scanner[identity]` (`impacket`).

The probe names a client principal in its AS-REQ, set by `connectors.kerberos_probe_principal`
(default `Administrator`, which exists by default on Active Directory and Samba AD DC). It is a
principal name, not a secret. An AS-REQ with no pre-authentication data is not a failed logon,
so the probe carries no lockout risk. A target written as an IP address adds one more AS-REQ of
the same kind, under a reserved placeholder realm (`QUIRK-REALM-PROBE.INVALID`), so the domain
controller's logs show one extra failed ticket request per IP target; see the realm rules below.
A KDC that requires pre-authentication answers that
request with an error that lists its supported encryption types, and the scanner now reads
that list. This was observed against a real Samba AD DC KDC on 2026-10-23 (lab `kerberos`
profile, reached on a remapped host port because the macOS KDC holds port 88): the default
principal returned `aes256-cts-hmac-sha1-96` only. The same lab KDC closes about half of its
TCP connections without sending a reply byte (42 of 90 direct probes across two runs on
2026-10-23, through Docker Desktop's port mapping). The scanner retries such a connection once over TCP,
then falls back to UDP, and the UDP answer goes through the same checks as a TCP answer. A UDP
probe that fails is never reported as `kerberos-no-preauth`: that row now comes only from an
AS-REP that answers the probe, over either transport. Measured against the same lab KDC on
2026-10-23 after this change: 65 real scans (20 each for `Administrator`, for a principal that
does not exist, and for an IP-literal realm, plus 5 at the default 10 s timeout) produced 0
`kerberos-no-preauth` rows. 17 of the 65 fell back to UDP; those came back as the etypes, as
`kerberos-etypes-unavailable-principal-unknown`, or as `kerberos-unreachable` when the UDP reply
did not arrive through Docker Desktop's UDP proxy.

If the KDC answers that the probe principal is unknown (for a host-name target, after the other
realms described below have been tried), the scanner emits the row
`kerberos-etypes-unavailable-principal-unknown`. This is an assessment gap: it derives no
finding and no direct score penalty, and it is not a statement that the KDC is safe. Since
scoring 4.0 (Phase 234), a Kerberos row with no scan error and no encryption types is counted
as a placeholder. That covers this row, `kerberos-no-preauth`,
`kerberos-etypes-unavailable-preauth-no-etype-info`, and a `kerberos-unreachable` row that records
no error. A placeholder does not make the identity domain assessed and is not counted as an
assessed endpoint. The KDC did answer, so the row is still a scan target, and it lowers the scan's
coverage (and therefore its confidence) instead of raising it. Before 4.0 such a row counted as
Kerberos evidence and as an assessed endpoint. To get a real assessment, set
`kerberos_probe_principal` to an account that exists.

A Kerberos row that records an error is not identity evidence either (Phase 234 code review).
That covers `kerberos-unreachable` with a connection error, a target that was never probed because
its name was invalid, `kerberos-etypes-unavailable-unrecognised-reply` and
`kerberos-etypes-unavailable-krb-error`. Before the fix such a row made the identity domain
assessed at a clean 25 out of 25 with no evidence, so a failed or unprobed KDC could raise the
score. It was already left out of the assessed endpoints, and it still counts as a scan error,
which lowers the hygiene and modern TLS subscores.

If the KDC answers that pre-authentication is required but its reply lists no encryption types
(no error data, error data that cannot be decoded, or error data that carries only other
pre-authentication hints such as a timestamp request), the scanner emits the row
`kerberos-etypes-unavailable-preauth-no-etype-info`. That reply proves the KDC requires
pre-authentication, so it is never reported as `kerberos-no-preauth`. It is treated the same way
as the principal-unknown row: an assessment gap with no finding, no weak-etype count and no UDP
retry.

If something answers on port 88 but not as a KDC, the scanner emits the row
`kerberos-etypes-unavailable-unrecognised-reply` and records the error on it. This covers a reply
that decodes as neither a Kerberos error nor an AS-REP (any decoding failure counts), a reply with
bytes left over after the Kerberos message, an AS-REP
for a different realm or principal than the probe's (realm and principal are compared without
regard to case), a reply that breaks Kerberos TCP framing (an HTTP or other non-Kerberos service,
or a declared reply length over 64 KiB), and a reply that is cut off or stalls partway through.
The row's reason names which of these happened. That row is never reported as
`kerberos-no-preauth`, derives no finding, and is not retried over UDP. Any other unexpected
error from the TCP probe gets the same row.

The TCP probe falls back to UDP in exactly these cases, and no others:

- the TCP connect fails (refused, timed out, host or network unreachable, or the target name
  does not resolve);
- the peer accepts but sends no reply byte before the timeout;
- the request cannot be sent;
- the connection fails with any other socket error before the first reply byte (for example,
  host unreachable reported after the connect);
- the KDC closes or resets the connection before sending any reply byte, and the one TCP retry
  also gets no reply byte (it closes, resets, runs out of the remaining deadline, or fails to
  connect, send or read), or the retry cannot be made (less than 0.25 s of the first attempt's
  reply deadline is left, or the address the first attempt reached is unknown). Only a zero-byte
  close or reset is retried. The retry connects only to the address the first attempt reached,
  and its connect, request and reply must all finish inside the first attempt's reply deadline;
- the KDC replies with a Kerberos error other than pre-authentication required (25) or
  principal unknown (6).

The UDP probe sends the same request to the same address and port and applies the same checks
as the TCP probe. Its outcomes:

- a pre-authentication required (25) reply gives the etype rows, or
  `kerberos-etypes-unavailable-preauth-no-etype-info` when it lists none;
- principal unknown (6) gives `kerberos-etypes-unavailable-principal-unknown`;
- any other Kerberos error code gives `kerberos-etypes-unavailable-krb-error`, an assessment
  gap like the other unavailable rows: no finding, no weak-etype count, and the error is
  recorded on the row (the KDC answered, so it is not reported as unreachable);
- an undecodable reply, an empty datagram, or an AS-REP for another realm or principal gives
  `kerberos-etypes-unavailable-unrecognised-reply`;
- a UDP timeout, a refusal, a send failure, or a name that does not resolve gives
  `kerberos-unreachable`, unless the TCP probe had already received a Kerberos error from the KDC,
  in which case the row is `kerberos-etypes-unavailable-krb-error` from that TCP error;
- `kerberos-no-preauth` comes only from an AS-REP that answers the probe (matching realm and
  principal, compared without regard to case), on either transport.

The UDP socket is connected to the probed address, so a reply from any other address is ignored
and times out as unreachable. UDP uses the address family the name resolves to, so an IPv6 KDC
is probed over IPv6 (an IPv4 address is preferred when a name has both).

Every leg is bounded, so a silent or misbehaving listener cannot stall the scan. A target has one
deadline of 4 x the Kerberos timeout (`scan.timeouts.kerberos_seconds`, default 10 s, so 40 s). It
covers every connect to every address the target resolves to, every request and every reply, and
the legs that follow. Each leg gets the Kerberos timeout or the time left on the target's
deadline, whichever is smaller, and the TCP leg stops early enough to leave the UDP leg its share.
Within the TCP leg, the request and reply share one 10 s deadline that starts after the connect.
The zero-byte retry connects only to the address the first attempt reached and gets only the time
left before that deadline for its connect, request and reply, so it never makes the TCP leg longer
than one attempt. A UDP fallback adds up to another 10 s. The LDAP probe that follows has one hard
10 s deadline covering its connect, bind and directory reads; a directory that answers slowly, a
byte at a time, is cut off at that deadline and the row records the LDAP leg as skipped ("LDAP
probe exceeded its 10 s deadline"). For an IP-address target the placeholder-realm probe is one
slice of one timeout: TCP gets half of it (connect, request and reply together, no retry) and UDP
gets what is left. A realm that no longer fits in the target's deadline is not probed, and the
stored `realms_tried` names it as not tried. Name resolution is not covered by these bounds
on any leg: each leg that connects to a host name resolves it first (the TCP retry does not; it
reuses the address), and only the system resolver limits how long that takes. The LDAP probe follows no referral, so a directory cannot redirect it to a
host the trusted-targets check did not see.

For a host-name target, the first realm tried is the FQDN's last two labels (for example
`dc01.corp.local` gives realm `CORP.LOCAL`; a deeper name keeps only the last two, so
`dc.corp.example.com` gives `EXAMPLE.COM`). That is only the first try: see the realm rules
below for a domain controller in a child domain. An internationalised name's realm is its IDNA
A-label (`kdc.пример` gives `KDC.XN--E1AFMKFD`), because RFC 4120 says a Kerberos realm string
should hold ASCII characters only. A target is probed, and reported, under exactly the name
the system resolver is asked for when the trusted-targets check resolves it: surrounding
whitespace removed, an IP literal as written, otherwise the IDNA A-label (`kdc.пример` is
probed and reported as `kdc.xn--e1afmkfd`). A trailing dot is kept in that name, so it stays
absolute, and is dropped only from the realm. A target that is not a usable host
name (empty, not a string, containing a NUL, a control or surrogate character or inner
whitespace, a name IDNA cannot encode, a name with an empty label or more than one trailing
dot, an IPv6 link-local address (`fe80::/10`) or any IPv6 address with a zone id such as
`fe80::1%en0` (use the KDC's host name or a global address instead), the unspecified address
(`0.0.0.0` or `::`; the kernel would probe the scanning host itself) or anything else in
`0.0.0.0/8`, a multicast or broadcast address, a short-form numeric IPv4 address such as `127.1`,
`10.1`, `2130706433`, `0x7f000001` or `010.0.0.1` (write the full dotted address or the host
name; `10.0.0.1.` with one trailing dot is still accepted), a name containing a backslash, or any form the
trusted-targets check would read as a different host, such as `host:port`, `[v6]` or a URL,
since the KDC port is always 88) is never probed, over Kerberos or LDAP. Neither is a
target whose request cannot be built, for example because impacket rejects the configured
`kerberos_probe_principal`. Either way the target gets a `kerberos-unreachable` row with
`scan_error_category` `invalid_input`. An IPv4-mapped address such as `::ffff:0.0.0.0` gets the same
treatment as its IPv4 form. A single target may be written as a YAML scalar
(`kerberos_targets: dc01.corp.local`); it is read as a one-item list, and any other value that
is not a list (a number, a mapping) is one target that is not a host name, so it is not probed. An etype the KDC lists
twice gives one row. `connectors.kerberos_probe_principal` may not contain a backslash, in YAML or
in the dashboard's Settings (impacket reads it as an escape); write `Administrator` or
`Administrator@REALM`.

When the first guess is wrong, the scanner asks the same host again. A domain controller in a
child domain, such as `dc.ad.corp.com` serving the realm `AD.CORP.COM`, answers a request for
`CORP.COM` with an error. If the KDC answers the first try with "wrong realm" (68), "client
unknown" (6) or "server unknown" (7), or with any Kerberos error that names a different valid
realm, the scanner tries other realms on that host, each at most once, in this order:

1. the realm named in the KDC's own reply;
2. the realm named in the reply to the placeholder-realm request (the same request an IP-address
   target gets, below);
3. the realm in the directory's rootDSE (the LDAP read is made once per target);
4. the host's own parent domain (`dc.ad.corp.com` gives `AD.CORP.COM`). This is a guess, and it is
   used only if its probe returns encryption types. A name with fewer than two labels after the
   first (`dc.corp.local`) has no such guess.

The scanner stops at the first realm that answers with encryption types (a KDC that answers
without requiring pre-authentication also counts, except for the parent-domain guess). Every
request goes to the host you listed; the scanner never follows a referral to another host. A
realm only selects the next request to the same host. The extra requests are real ticket requests
that fail, so a wrong first guess adds failed ticket requests to the domain controller's log: one
for the placeholder realm and, normally, one for each other realm tried (up to four more). They
all stay within the target's deadline.

A target gives one set of rows. When a later realm answers, only that realm is reported. When none
does, the first try's row stays, and its stored `kerberos_scan_json` gains `realms_tried` (each
realm, where it came from and what it answered) and `realm_discovery` (the steps that named no
realm). Those keys are stored with the row; the report and the dashboard do not show them. One
exception: if a realm the host itself named (in a reply, in the placeholder reply or in the
rootDSE, never the parent-domain guess) answers "principal unknown" or "pre-authentication required"
without encryption types, that row is reported under that realm instead of the first wrong-realm
row, because the wrong-realm row would hide the real cause. That is usually a probe principal that
does not exist: set `kerberos_probe_principal` to an account that does.

If a realm the host itself named was not reached (no reply on either transport, or no time left
before the target's deadline) and no realm gave encryption types, the reported row is a scan
error naming that realm. It counts as one scan error, and the report and the dashboard show it
as an INFO "Informational protocol observation" with that text as its detail. When another realm on
the same host did give encryption types, those rows are reported as usual and one extra row carries
the scan error, so a weak encryption type of the lost realm is not marked resolved. A silent LDAP port,
a realm that was never named, and a plain "principal unknown" answer stay without an error.
A Kerberos row that lists no encryption types (principal unknown, KRB-ERROR, unreachable) is never
proof that a weak encryption type is gone: a later scan that finds only such a row at that host
and port leaves the earlier Kerberos finding open instead of marking it resolved. Findings of
other protocols at the same host are judged as before.

A weak encryption type is marked resolved only when the realm it was found in was read again. One
domain controller can answer for more than one realm, so clean encryption types of another realm
leave the finding open. When a finding was seen in several realms over time, each of them must be read
again without the weak type, in one scan or in turn. If a realm was retired or renamed, or the scanner
now stops at another realm first, the finding therefore stays open; the scan log names the realm that
was not read again.

Measured on 2026-12-27 against the chaos-lab Samba AD DC, with the host name `dc.quirk.corp.com`
standing in for the child-domain case (first guess `CORP.COM`, real realm `QUIRK.LAB`): before the
change the target was reported as principal unknown under `CORP.COM` in 3 of 3 runs. After it,
one run found `QUIRK.LAB` through the rootDSE and gave the `aes256-cts-hmac-sha1-96` row, one met
dropped requests and was reported as `kerberos-unreachable`, and one reported principal unknown
under `CORP.COM` with `QUIRK.LAB` unreachable in `realms_tried`. Samba answers an unknown realm
with error 6 and echoes the realm it was asked, so steps 1 and 2 named nothing here. With an
account that does not exist, 2 of 3 runs were reported under `QUIRK.LAB` as principal unknown,
with `realms_tried`, and one met dropped requests. The lab KDC drops about half of all TCP connections and UDP requests
for the old and the new scanner at the same rate (TCP zero-byte closes 26 of 48 against 27 of 48,
UDP timeouts 22 of 48 against 21 of 48), so a single run can still miss the realm, and more
realms tried means more chances to meet a dropped request. The reply shapes of a real Microsoft
Active Directory domain controller were not measured: only Samba was. The Microsoft shape (error
68 naming the real realm) and the MIT shape (error 6 or 7 echoing the asked realm) are covered by
tests that replay those replies, not by a live capture.

An IP address is never used as the realm (Phase 266). Before that, an IP-literal target's address
was itself the realm, and a real KDC answered that the principal was unknown in that realm, so a
bare IP address gave the principal-unknown row, never the etypes (measured against Samba on
2026-10-23). For an IP-address target the scanner now finds the realm in this order:

1. It sends one AS-REQ under the reserved placeholder realm, over TCP and, if TCP gets no reply,
   over UDP, so a KDC that listens only on UDP is assessed too. If the KDC answers with a
   wrong-realm error, or an error that names a different valid realm, that realm is adopted and
   the normal probe runs once under it. The placeholder is never reported or used as a row's realm.
2. Otherwise it reads `defaultNamingContext` from the directory's rootDSE (a base-scope read of
   the empty DN) over the same anonymous LDAP connection the LDAP leg already makes
   (`DC=corp,DC=local` gives `CORP.LOCAL`). If the directory names a realm although the KDC was
   silent, that realm is probed as usual.
3. If neither names a realm, the target gets one `kerberos-unreachable` coverage row with
   `realm` empty and `scan_error_category` `exception`. Its reason depends on what the KDC did:
   - Nothing answered on TCP or UDP: "the KDC did not answer: the target is an IP address, nothing
     replied on TCP or UDP port 88, and the directory did not expose a realm; check that the host
     runs a KDC and is reachable, or use the KDC's host name".
   - The KDC replied without naming a realm (a TCP reply that is not a Kerberos error counts as a
     reply): "realm unknown: the target is an IP address, the KDC reply did not name a realm, and
     the directory did not expose one; use the KDC's host name".

   Either reason is followed by the steps it tried. Both rows count as a scan error for a target
   that was probed: the Kerberos phase reads `ran`, and the row counts in confidence and in
   Trends like a KDC error reply. A target that did not answer is counted the same way as a
   host-name KDC that did not answer. Neither is reported as a refused configuration entry.

There is still no separate realm setting. Measured on 2026-12-22 against the chaos-lab Samba AD DC
by IP address: the KDC answers the placeholder AS-REQ without naming a realm, and step 2 reads
`DC=quirk,DC=lab` from the rootDSE, so the target is probed as `QUIRK.LAB`. Measured again on
2026-12-27 against the same lab: an IP target with the right realm still gave the same row in 3 of
3 runs, with no extra probe, and an IP address with nothing listening was reported as "the KDC did
not answer" in 3 of 3 runs, where the earlier scanner called it realm unknown.

#### SAML scanner

Fetches the SAML IdP metadata (or OIDC discovery document) for each entry in
`saml_targets`, classifies the signing and encryption certificates by key algorithm
and size, and flags SHA-1 algorithm URIs in `SignatureMethod` and `alg:SigningMethod`
elements ("SHA-1 algorithm URI detected in SAML metadata"). Requires no extra —
`lxml` is a core dependency.

From 5.29 (Phase 238) a SAML target counts as answered only when it returned SAML 2.0 metadata
(an `EntityDescriptor` or `EntitiesDescriptor` root) or an OIDC discovery document. An HTML login
page, an HTTP error, other XML or a non-discovery JSON document reads `unexpected-response` with a
detail such as `not SAML metadata (HTML page)` or `HTTP 404`, and is not parsed into rows: point the
target at the IdP's metadata or discovery URL. Metadata served with a byte-order mark, or from a
`.well-known` URL, still reads answered.

#### Email scanner

Probes 7 email-TLS ports per target — SMTP `25`/`465`/`587`, IMAP `143`/`993`, POP3
`110`/`995` — handling both implicit TLS and STARTTLS upgrades. Gated by
`connectors.enable_email`. Findings include "STARTTLS downgrade risk on SMTP" (port 25
only, when TLS was actually negotiated), "Weak cipher suite on email TLS endpoint", and
"Non-PFS cipher suite on email TLS endpoint". Requires no extra — `sslyze` is a core
dependency.

**Weak suites and what a scan costs a mail server (Phase 278, scoring 4.3).** Mail ports get the same
complete suite check as brokers, in two steps, so that a mail server that throttles noisy clients is not
asked more than it needs to be:

| Case | Connections per port, sslyze 6.3.1 | Connections per port, sslyze 7.1.0 |
|------|---------------------|---------------------|
| The first step finds a weak suite (certificate, TLS 1.2 and 1.3 enumeration) | about 170 | about 15 |
| Clean server, both steps (TLS 1.0 and 1.1 enumeration is the second step) | about 413 | about 33 |
| A server that accepts nearly every suite | about 169 | about 76 |
| A server that resets instead of sending an alert | 413 to 421 (8 more than the clean figure) | 33 to 69 (36 more than the clean figure) |
| STARTTLS not offered | 2 | 2 |
| TLS 1.0 or 1.1 only | about 421 | about 33 |

The numbers depend on the installed sslyze, because sslyze 7 sends up to 40 cipher suites in one handshake and
sslyze 6 sends one suite per handshake. Measured on loopback, they are the same for a mail server on a STARTTLS or
an implicit-TLS port. The time on loopback is 0.2 to 0.5 s per port on sslyze 6 and under a second on sslyze 7.

The second step runs only when the first step finished and found no weak suite, and after the other
work on that port. A step that stalls or is refused gives an empty verdict and no second step. Each
port has a deadline of **240 seconds** (`EMAIL_PORT_DEADLINE_SECONDS` in `quirk/scanner/email_scanner.py`)
for the whole check; the first step is stopped at 220 so that **20 seconds** (`EMAIL_FALLBACK_RESERVE_SECONDS`)
remain for one plain handshake, which means a slow server never loses its negotiated version, suite or
certificate fields: it gets an empty verdict only. On a link with 100 ms round trips both steps take
about 100 seconds per port on sslyze 6 (a few seconds on sslyze 7); at 250 ms sslyze 6 needs about 258
seconds, so the second step is cut and the verdict stays empty. **A mail server may throttle or log the connections** (Postfix logs "Connection rate
limit exceeded"; Dovecot logs dropped logins); if you see that, scan fewer hosts at once or allow-list
the scanner. Per host, at most 3 sslyze workers, 7 built-in-check workers and 2 confirmation workers are
used at a time, and at most 64, 64 and 32 across the scan, so a few stalling mail servers cannot take all of
them. A port that finds no worker free for sslyze reads `sslyze_fallback = no_sslyze_slot`; one that finds
none for the built-in check either reads `tls_blocker_reason = NOT_ASSESSED`, and the scan prints one
warning naming the count and the ports. The 240 seconds start when the port's sslyze worker is granted, not when
its task starts, and the wait for a worker is itself bounded at twice the deadline (480 seconds); a port that waited
that long without a worker says so in the warning (the host's other ports kept its workers busy) instead of blaming
a stalling host. One mail host whose ports all stall costs about 260 seconds. A broker port runs its sslyze check on
the same kind of bounded worker (600 seconds, 32 workers, 3 per host); if no worker is free or the run does not
finish, and the port listens, the row reads `sslyze_fallback = no_sslyze_slot` or `sslyze_timeout` with a
`scan_error` saying the cipher suites were not enumerated, is scored like the sslyze API error row (nothing), and
one warning names the host:port values. A mail server that accepts the connection and then limits it
(an SMTP 4xx greeting, an IMAP BYE, a POP3 -ERR, or a close before the greeting) gives
`tls_blocker_reason = NOT_ANSWERED`; if sslyze connected but ended no TLS command it reads
`sslyze_fallback = not_conclusive`. None of these rows is charged, raises a finding or closes one (see
Report Interpretation §5.3). An SMTP 4xx after EHLO, or a refusal in the middle of the dialogue, is still a
scan error and still costs points (ledger row 261228-mail-mid-dialogue-refusals-charge-scan-error).
Known limit: a `clean` mail verdict is an observation, not a proof. A server that refuses connections at random can, rarely, answer both confirmations like a refusal and read `clean` while it accepts a weak suite (ledger row 261228-mail-suite-check-random-refusals-can-read-clean). The same limit holds for message brokers: the broker scanner uses the same suite check and the same double confirmation, so a broker that refuses connections at random can, rarely, read `clean` while it accepts a weak suite.

From Phase 265 a mail server that answers on port 25, 587, 143 or 110 without offering
STARTTLS raises HIGH "Mail service does not offer STARTTLS". The endpoint counts as assessed.
A server that offers STARTTLS and then fails the upgrade is still a scan error. A mail port
that cannot be reached (no route, network or host down, DNS failure) counts like a closed port:
it raises nothing and is never counted as plaintext.

**Which hosts it probes.** The email scanner probes every host where the port scan found a TLS
listener, plus every other target host where the port scan found any open port. A mail server
whose banner the port scan could not identify is therefore still probed. A target host with no
scanned port that answered is not probed. The scan names those hosts in one INFO
"Email scanner did not probe some target hosts" (up to ten hosts, then a count) and logs the
same warning. The
hosts were not checked; the notice does not mean they are clean. To probe a mail-only host, add
its mail ports (25, 465, 587, 143, 993, 110, 995) to `scan.ports_tls` and re-scan. When no host
qualifies, the email phase is skipped as `no-eligible-targets`.

#### Broker scanner

Probes message-broker endpoints across five protocol families: Kafka (configurable
listeners), AMQP (RabbitMQ), Redis, Azure Service Bus (per `broker_azure_namespaces`),
and Amazon SQS (per `broker_sqs_regions`). Findings include plaintext-listener
detection ("Plaintext Kafka listener detected", "Plaintext AMQP listener detected",
"Plaintext Redis listener (no auth)") and weak TLS configuration ("Weak cipher suite on
broker TLS endpoint"). Gated by `connectors.enable_broker=true` and requires
`quirk-scanner[motion]` for its Kafka/Redis clients (`sslyze`, which drives the TLS probe
itself, is a core dependency).

A plaintext Kafka listener is reported only when the port answers a Kafka ApiVersions
request with a reply that echoes the request's correlation id; a port that merely accepts the
connection, or answers as Redis, AMQP or TLS, is not. Known limit: a Kafka broker older than
0.10 has no ApiVersions request, closes the connection and is not detected. A plaintext AMQP
listener is reported only when the port answers the AMQP protocol header with a Connection.Start
frame or with the AMQP header a broker sends back for an unsupported version; a TLS alert, a
Redis or Kafka reply, an exact copy of the probe's own header (an echo service), or silence is
not AMQP. Both rules apply to new scans; stored rows keep
their findings until re-scanned.

Plaintext Redis is reported only when the port answers a Redis PING with a real Redis reply
(`+PONG`, `-NOAUTH` or `-DENIED`). A POP3 `+OK` greeting, a `-ERR` line or an array reply is not
Redis. From Phase 265 the port-fingerprint stage also sends this PING to a port that does not
complete a TLS handshake, so plaintext Redis is found on any scanned port, not only on the broker
scanner's default and `broker_targets` ports. Such a port reads HIGH
"Plaintext Redis listener (no auth)" instead of MEDIUM "TLS handshake blocked assessment". The row is recorded even when
the broker scanner is off, and there is one row per host and port. A fingerprint cache entry
written before the upgrade keeps its old classification until the cache is refreshed.

**Redis titles (Phase 277).** The title follows what the server answered to the PING. A `+PONG`
keeps "Plaintext Redis listener (no auth)". A `-NOAUTH` or `-DENIED` reply, and an old stored row
that did not record the reply, read "Plaintext Redis listener", and the text says what is known: a
password is asked for but it and the data cross the network in clear text (`-NOAUTH`); protected mode
refused this remote client but the listener is reachable in plaintext (`-DENIED`); the reply was not
recorded, rescan to record it. Severity stays HIGH. Both titles are the same item for closure,
tickets, Trends and Compare, so a listener that gains a password, or an old finding rescanned under
the new title, is never shown as closed and reopened. `-NOPERM` is still not read as Redis.

**Which hosts it probes (Phase 277).** The broker scanner probes every host where the port scan
found a TLS listener or any other open port, the host of a recorded plaintext Redis, and every host
named in `connectors.broker_targets`. This contacts the broker default ports (Kafka 9092, 9093,
9094; RabbitMQ 5672, 5671; Redis 6379, 6380) on more hosts than before; it adds no new port. A
refused port costs nothing, a silent one a few seconds.
RabbitMQ credentials, default or configured, and the management probe go to three kinds of host
only: one with a TLS listener, one where the scan recorded a plaintext Redis, and one named in
`broker_targets`. A host probed only because some port was open never gets them, also with
`allow_cleartext_broker_probe` on. Such a host gets a broker TLS row only when the broker answered
its own greeting, so a broker that demands a client certificate there leaves no row: name it in
`broker_targets` to keep it. Hosts left out are named in the INFO notice "Broker scanner did not probe
some target hosts" (up to ten names, then a count). Three texts exist, one per path, and each says
only what is true on its path:

- the phase ran, and these hosts had no open port among the ports the scan checked: "No open port was
  found on them among the ports this scan checked, so the broker scanner did not contact them. To
  probe a broker-only host, name it in connectors.broker_targets (host, or host:port for a
  non-default port)."
- the scan ended early because no host had an open port (with nmap discovery the notice also names
  hosts that answered but had nothing open): "The scan ended before the broker check because no host
  had an open port among the ports it checked, so connectors.broker_targets was not probed either.
  Add the broker's port to the scanned ports (scan.ports_tls), then re-scan." The scan prints this,
  writes no results and no report, and the job page shows it as the broker scanner's coverage
  detail. Adding the port to `scan.ports_tls` helps in the default and `custom` nmap port scopes
  only: with `top1000` nmap ignores `scan.ports_tls`, and with `all` it already checks every port.
- a resumed scan: "No open port is on record for them in this resumed scan, so the broker scanner
  did not contact them. To probe a broker-only host, name it in connectors.broker_targets (host, or
  host:port for a non-default port), or re-run the scan from the start."

These hosts were not checked; the notice does not mean they are clean.

**How a listed TLS port gets its label (Phase 277).** On a port you list in `broker_targets` the
scanner finishes the TLS handshake and then sends each family's own harmless greeting (Redis PING,
Kafka ApiVersions request, AMQP header; no credential). The family that answers names the row: a
TLS Redis on 26380 reads REDIS-TLS, not KAFKA-TLS as before. If none answers, for example because a
client certificate is required, the port's default family names it, else the first family, and the
row says "type could not be confirmed". That marker appears in the "Weak cipher suite on broker TLS
endpoint" description as one sentence ("The type of broker on this port could not be confirmed: it
answered none of the Kafka, AMQP or Redis greetings, so the protocol label is a best guess."). The
Motion page does not show the marker yet.

**When "Weak cipher suite on broker TLS endpoint" closes (Phase 277).** The finding is raised from
the one suite the broker row stores, but it closes only on proof about all suites. A rescan closes
it when the scan finished a complete suite enumeration of that host and port (TLS 1.0, 1.1, 1.2 and
1.3, all four finished) that accepted at least one suite and found no weak one, or when the port now
answers in plaintext only (the plaintext finding then applies). The verdict is stored per row as
`tls_suite_check` (`clean`, `weak`, or empty), with the weak suite names beside it in `tls_weak_suites`. It stays open although the server was fixed when:

- the finding comes from a scan made before this release: the verdict is empty, and one complete
  rescan after the fix is needed;
- the check was partial or failed: sslyze failed or a cipher command did not finish;
- a weak suite is still accepted in any protocol version, for example when TLS 1.3 was enabled and
  the weak TLS 1.2 suites were left in place;
- the port is a default Redis port (6379 or 6380) that you did not list and that did not answer the
  greeting: the enumeration only runs after the PING was answered;
- the same port is also seen by the TLS scanner: that scanner's findings close only in a deep TLS
  scan (`scan.tls_enum_mode: deep`), and a port that both scanners report closes only when both
  rechecked it. In fast mode the broker finding at such a port reads `not_observed`, measured live
  on the chaos lab.

**Cost of the check.** For every TLS broker port the enumeration makes about 400 connections
(measured 413 on a default Redis port with sslyze 6.3.1, of which about 405 are failed handshakes; sslyze 7 needs far fewer, about 33), because sslyze tries
every cipher suite of four protocol versions one by one. On loopback this took 0.01 to 0.25 s per
port; over a network allow a few seconds per port. A broker phase over eight listed ports on one lab
host took 222 s on the previous release and 230 s on this one (the same 230 s with and without the
complete-check rule), almost all of it in default ports that refuse or stay silent. **Brokers may
log many failed handshakes** while the check runs: the lab's Redis servers logged hundreds of "no
shared cipher" lines, Kafka logged "Unexpected error ... closing connection" warnings and RabbitMQ
logged "client unexpectedly closed TCP connection" warnings. The lab brokers stayed healthy and
answered afterwards, also after 400 extra connections on each of their four TLS ports.

**A weak suite beside a better one raises the finding (Phase 278, scoring 4.3).** A broker that accepts a
weak suite but negotiates a better one first, for example a server that offers TLS 1.3 and still accepts
weak TLS 1.2 suites, used to store only the better suite and raise no finding. The finding is now raised
from the complete check's verdict (`weak`), also when the stored suite is better and also when the row
stores no TLS version, and the description names the weak suites and what is true of them: no encryption
(NULL), no server authentication (anonymous), export-grade or broken cipher or hash (export, DES, 3DES,
RC4, RC2, IDEA, MD5), or RSA or static key exchange with no forward secrecy. ECDHE and DHE suites with
AES-CBC are not flagged, and an ECDHE suite is never called non-forward-secret. The suites that already
cost points without a finding behind them (NULL, anonymous, export, DES, 3DES, RC4, RC2, IDEA, MD5) are
now named by it, so an estate that holds one scores lower: the finding is HIGH and a HIGH finding limits
the score to 61 on the clean companion estate (75 before; 84 to 68 for a family of one row). It closes
only on a `clean` verdict of a later complete check of the same host and port; an empty verdict and a
`weak` verdict both leave it open.

A broker that resets or closes the connection, instead of sending a TLS alert, when QUIRK offers a
switched-off TLS version is not read as refusing. A reset or close counts as a refusal only when it
happens twice, each time followed by a control handshake that the server accepts, and a timeout never
counts. The same rule applies to mail ports. The check therefore costs extra connections on such a server:
measured on a mail port that resets, 413 to 421 on sslyze 6.3.1 and 33 to 69 on sslyze 7.1.0 (see the
table under "Email scanner"). A server that cannot be confirmed keeps an empty verdict, never `clean`.

**Non-default ports (Phase 190, TRIAGE-06):** each family's default port table is fixed; to
also probe a broker running on a non-standard port, list it in `connectors.broker_targets`
(`host` / `host:port` / `[ipv6]:port`). Declared ports are probed *in addition to* the
defaults — this can only widen coverage, never narrow it. An explicitly-named `host:port` that
never responds produces exactly one `ADVISORY` row (severity `INFO`,
`BROKER/target-unreached`) rather than failing silently. See
[`docs/configuration.md`](configuration.md) for full syntax and semantics.

#### PQC-hybrid probe

Runs as its own phase and never through `sslyze`, whose bundled OpenSSL cannot complete
a hybrid handshake. For every TLS target it runs one `openssl s_client` subprocess and
records a TLS endpoint tagged `pqc-hybrid-detected` when the negotiated TLS 1.3 group is
`X25519MLKEM768`; the probe has an 8-second timeout and there is no config key to
disable it. If the scanning host's own `openssl` does not list ML-KEM
(`openssl list -kem-algorithms`), the probe cannot test the target, and it emits an
`ADVISORY` row (`pqc-hybrid-detected|advisory=openssl-too-old`) instead. That advisory is
not a hybrid detection: it is counted in `pqc_probe_inconclusive_count`, not in
`pqc_hybrid_endpoint_count`, so it earns no agility credit and does not lift the "no
post-quantum key exchange observed" ceiling. The reason is that the scanning host could not
test the target, so nothing post-quantum was observed. Run the scan from a host whose
OpenSSL is 3.5 or later to get a real answer. A real detection's extra TLS row is the same
server as its ordinary TLS row: it is not counted as a failed handshake, a second endpoint
for coverage, a key-reuse member or a burndown source.

#### S/MIME scanner

Binds anonymously to each LDAP entry in `smime_targets` (`ldap://host:port`,
`ldaps://host:port`, or a bare `host[:port]`) and pages through the AD
`userCertificate` and `userSMIMECertificate` attributes. The search base is
`smime_search_base`, or a base DN derived from the target's Kerberos realm; with
neither, the target is skipped. An `ldaps://` target is read over TLS; its certificate is not verified,
because no password is sent. A certificate is read whatever option the server attaches to the
attribute (OpenLDAP answers `userCertificate;binary`). Only certificates that fail a check are emitted (one
row per certificate, protocol `SMIME`): HIGH for a weak signature algorithm or an RSA
key under 2048 bits, MEDIUM for an expired certificate that is otherwise sound. The finding names the certificate
holder's distinguished name (sanitised), so it appears in client report deliverables. A target that
cannot be bound or searched gets one `smime-unreachable` row carrying the error instead. It reads
no mailbox content or message envelope data. Gated by `connectors.enable_smime`; needs
`ldap3` from `quirk-scanner[adcs]`.

#### AD CS scanner

Enumerates the CA and certificate-template objects under the target domain's
`CN=Public Key Services` container with read-only LDAP; it never enrolls, requests, or
writes anything. A CA with a weak signing algorithm or RSA key is HIGH. Templates are
checked for the LDAP-observable conditions: ESC1, ESC2 and ESC3 are HIGH, and a template that
carries the Subordinate CA EKU is a MEDIUM partial signal for ESC6 (ESC6 itself is a CA-level flag that
LDAP cannot read). ESC4, ESC5,
ESC7 and ESC8 cannot be observed over LDAP, so each target gets one
`coverage-gap|ESC<n>|reason=not-ldap-observable` row per class, reported as one INFO "AD CS escalation
checks not observable over LDAP" finding per host and port that counts in the Identity score. Gated by
`connectors.enable_adcs`; credentials come from `adcs_user` and `adcs_password` (or the
`QUIRK_ADCS_PASSWORD` environment variable); needs `ldap3` from `quirk-scanner[adcs]`.

The password is sent only over TLS to a server whose certificate verifies, so write the target as
`ldaps://host` when you configure a login. If a private CA signed the domain controller's certificate,
set `adcs_ca_file` to that CA's PEM file. `security.allow_insecure_adcs_password: true` allows plain LDAP and
unverified certificates; use it only on a network where a readable password is acceptable. Releases
up to 5.35.0 opened a plaintext connection even for an `ldaps://` target. If you ran one with a login,
change that account's password.

The scanner reads each directory attribute whatever option the server attaches to it, so a CA
certificate returned as `cACertificate;binary` is read like `cACertificate`. Names are compared
without regard to case, and values returned under several options of one attribute are read as one
list. A CA that is published with a weak signature hash or a small RSA key is reported whichever
form the directory uses.

Every check the scanner could not make is recorded and reported, not dropped. Each one is one LOW
row on the target (protocol `ADCS`, category `exception` unless noted) and reads as one INFO finding,
"AD CS checks not completed", whose description names what was lost. That finding counts as a scan
error and can lower confidence. The absence of an AD CS finding for the lost part is not a clean
result. The cases are:

- The password was withheld: the target does not use TLS, `adcs_ca_file` cannot be read (neither is
  contacted, category `invalid_input`), or the certificate did not verify. The finding names which one
  and the setting that fixes it. The scan does not retry without the login.
- The LDAP bind failed, or no configuration naming context was found: all AD CS checks on the
  target gave no result (`adcs-unreachable`). When no configuration naming context was found, the
  category is `config` instead.
- The search for CAs or for certificate templates raised an error: the other one still ran. If the
  search had already returned entries, those were assessed and the row says the checks may be
  incomplete; if it returned none, the row says the checks were not run. The same goes for a search
  that ended with an LDAP result other than success. When the directory schema also lacks an
  attribute a check reads, a second row names the lost check. Rows stored by earlier
  scans carry no entry count and keep the old text.
- A search ended in an LDAP result other than success without raising an error (for example size
  limit exceeded, result 4): the row names the result code. Entries the directory returned before it
  stopped are still assessed, and the row says the checks may be incomplete. The scanner follows no
  referral (result 10), so a referral is reported the same way.
- A CA has no readable certificate (`ca|cn=<name>|not-assessed`): one row for that CA, named in the
  finding, whether the directory holds no certificate for it, one that cannot be parsed, or only
  some that can. Certificates that can be read on the same CA are still assessed.
- The directory's published schema lacks an attribute a check reads (`adcs-schema-gap`): the
  scanner asks only for attributes the schema has, runs every check it still can, and reports one
  row for the CAs or one for the templates. The finding names the missing attributes and the checks
  lost or only partly run. For templates, a missing name flag, enrollment flag, RA signature or
  extended key usage loses ESC1, and the application policy and extended key usage between them
  lose or partly lose ESC2, ESC3 and the ESC6 signal. A missing `cACertificate` loses the CA
  signature-hash and RSA-key checks. A scan never reports a weakness from an attribute it could not
  read. Attributes no check reads (`msPKI-Minimal-Key-Size`, `pKIKeyUsage`) are not requested and
  never cause a row.

When LDAP answers "no such object" (result 32) for the CA container, the template container, or
both, the directory itself reported that the container does not exist. The finding says so. AD CS
may not be installed on that directory, the scan account may not be allowed to see the container
(Active Directory reports a hidden object as missing), or the search base may be wrong. QUIRK cannot
tell which. It is neither a scan failure nor a clean result: the directory answered, but the checks
asked for produced no result, so no AD CS finding exists for the part that was not searched. If
AD CS is not used there, remove the target from `adcs_targets`; the finding is then not raised
again. If AD CS is used there, check that the target is a domain controller of the
forest where it is installed and that the scan account can read `CN=Public Key Services`. The scanner takes the forest's
configuration naming context from the directory's own rootDSE. `adcs_search_base` (a domain DN such
as `dc=corp,dc=com`; the scanner adds `CN=Configuration,` in front of it) is used only when the
directory does not publish a configuration naming context, so with a directory that publishes one
changing `adcs_search_base` changes nothing. Both containers missing for one cause give one finding,
not two. It still counts once in the scan-error total, because the checks asked for gave no result.
Two lost areas on one host, for example the CA search and the template search, are two findings.

#### Code-signing inventory

Opt-in through the `--inventory-code-signing` CLI flag; `connectors.enable_codesign` does
not change scan behaviour. It finds code-signing certificates from two sources: LDAP
`userCertificate` attributes on `codesign_targets`, read with an anonymous bind, and the
Extended Key Usage OIDs the TLS scanner records for each leaf certificate it captures, so a
scanned server whose certificate carries the CodeSigning EKU is reported even with no LDAP
target configured. Findings use
protocol `CODE_SIGNING`: HIGH for a SHA-1 signature, an RSA key under 2048 bits, an EC
key under 256 bits, or an expired certificate, and MEDIUM when expiry is within 90 days.
The LDAP source needs `ldap3` from `quirk-scanner[adcs]`.

#### OpenAPI spec scanner

`--openapi-spec FILE_OR_URL` parses a local spec file, or an HTTP(S) URL that is inside the
scan targets, and emits `OPENAPI` rows: one per security scheme (`security_scheme:<name>`), one
per plaintext `http://` server (`plaintext_server`, stored with the host and the port the server
entry declares, or 80), and one per API for all operations with no security requirement
(`unauthenticated_operations`, with the count and up to 20 `METHOD path` entries). OpenAPI 3
`servers` and Swagger 2 `host`, `basePath` and `schemes` are read, and user information in a server
URL is dropped. A spec containing an external `$ref` is refused, and specs over 10 MB are rejected
before parsing. Without the `[api]` extra the scanner returns a single `missing_extra` row
instead of scanning. See §3.2 for the interactive active fuzzer that builds on the same
spec.

Limits on a spec: A spec whose YAML aliases stand for more than 10 million nodes or 50 million characters when expanded, or that refers to itself, is refused before it is read. At most 200 plaintext server rows and 200 security scheme rows are written per spec; the HIGH finding says how many further servers were left out, and a log warning gives the count of schemes left out.

Two of the rows are findings (scoring 4.3): HIGH "API spec declares a plaintext HTTP server" and
MEDIUM "API operations without authentication". They are read from the spec and say so ("it was
not tested against the server"): QUIRK does not call the servers the spec names. What to do with one:

1. Open the spec and change the server entry to `https://` (HIGH), or add a security requirement to
   the operations listed in the finding (MEDIUM), or confirm that they are meant to be public.
2. Fix the server as well, because the spec is only the statement of what it should be: redirect or
   close the plaintext HTTP port.
3. Scan again with the corrected spec and check that the finding is gone from the new report.
4. Close the ticket by hand. **OpenAPI findings never close by themselves**: no stored evidence says
   which spec a scan read, so a scan with no spec, a spec that failed to load or another spec cannot
   prove the fix, and QUIRK refuses to close on any of them.

A plaintext server on `localhost`, a `*.localhost` name, 127.0.0.0/8 or `::1` is shown as an INFO
row and raises no finding (a development entry). Any other host, a private address included,
raises the HIGH. A server entry with no usable host raises one HIGH under host `unknown` that says
so. The MEDIUM is still raised for a spec whose only server is loopback. Two scans or two pushed
payloads that name the same server give one finding in a merged view, and its text says how many
scans declare it.

#### REST crypto-posture fuzzer

`--fuzz` (with `--openapi-spec`) sends a bounded number of live requests to the API:
it checks for accepted TLS downgrades (`tls_downgrade_accepted`), weak ciphers
(`cipher_weak`), a missing HSTS header on an HTTPS response (`hsts_missing`), a spec that declares authentication
and a plaintext `http://` server (`http_creds`, MEDIUM, read from the spec and not tested, and replaced by the HIGH OpenAPI finding when the same scan also found a plaintext server in the spec), and, with `--fuzz-jwt-alg-confusion`, JWT algorithm-confusion
(`alg_confusion`). It sends its probes under the base path the spec declares (for example `/v1`),
while the host and port stay the configured target's. It refuses to run unless an operator types `CONFIRM` at a terminal,
and `--fuzz-budget` is capped at 500 requests. The full behaviour, including why it is
interactive-only, is in §3.2. Needs `quirk-scanner[api]`.

#### Hardware, SNMP and OT/ICS fingerprinting

These scanners identify network devices rather than crypto endpoints, and they write
advisory `hardware_devices` rows with no score impact. Hardware fingerprinting needs no
flag: while an SSH target is scanned, the SSH banner is matched against the hardware
catalog; when the banner does not identify the vendor, a best-effort probe of the device's
HTTP management interface is tried instead. SNMP (`--enable-snmp`) and Modbus/BACnet
(`--enable-modbus`, `--enable-bacnet`) are opt-in, need `quirk-scanner[hw]`, and are covered, with their safety rules, in §9.

### quirk doctor

Pre-engagement health check. Runs eight diagnostic categories (the scanner-binaries
category checks three binaries) and prints a Rich-formatted table. Exit code is the
machine-readable signal:

- `0` — all non-informational checks pass; QUIRK is ready to scan
- `1` — one or more non-informational checks failed; address before scanning

#### Usage

```bash
quirk doctor
```

It takes no arguments: `quirk doctor --help` prints usage and exits 0 without running any check, and any extra argument is a usage error (exit status 2). Invoke before each client engagement.

#### Categories

| # | Category | Severity | Failure exits 1? |
|---|----------|----------|------------------|
| 1 | Python environment (>= 3.10 and < 3.15) | non-informational | yes (any version outside 3.10-3.14 fails, QRK-INSTALL-005) |
| 2 | Scanner binaries (`nmap`, `syft`, `semgrep` in PATH) | informational | **no** (a missing binary is reported but does not set exit 1). When `syft` or `semgrep` is absent and its scanner is enabled with targets in `./config.yaml` (`connectors.enable_container` + `container_targets`, or `connectors.enable_source` + `source_targets`), the row reads "configured but missing" and names the install code (QRK-INSTALL-007 / QRK-INSTALL-008); exit status stays 0 |
| 3 | Compliance framework freshness (within `STALENESS_THRESHOLD_DAYS`) | non-informational | yes |
| 4 | QRAMM module availability | informational | **no** |
| 5 | Database (`QUIRK_DB_PATH` if set, else `./quirk-output/quirk.db`, or the one existing legacy `./quirk.db` / `./output/quirk.db`; more than one legacy file is a failure) | non-informational | yes (unreadable `QUIRK_DB_PATH`, unopenable database, an existing database file that is not writable, a path that exists but is not a file, a path whose first existing ancestor is not a writable directory, or more than one legacy file); a database that has not been created yet under a writable directory is informational (it is created by the first scan). Doctor never creates the database or its directory |
| 6 | Configuration (`./config.yaml` parses) | non-informational | yes (malformed); informational only if file is absent |
| 7 | Network connectivity (DNS lookup of `example.com`) | informational | **no** |
| 8 | Dashboard process (HTTP HEAD to `http://127.0.0.1:8512/`) | informational | **no** |

The Python check accepts the same range as the package metadata (`requires-python`):
3.10 up to and including 3.14. Python 3.15 is not yet supported. Missing optional binaries
(including a "configured but missing" `syft` or `semgrep`) and a not-yet-created database are
reported with `[!]` and leave the exit status at 0; a
Python version outside the range, a failed core import, stale compliance data or an
unreadable database still exit 1.

#### Symbols

- `[✓]` — check passed
- `[!]` — informational status (never causes exit 1)
- `[✗]` — check failed (causes exit 1 if non-informational)

#### Examples

```text
$ quirk doctor
                        QU.I.R.K. Health Check
┏━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Check                   ┃ Status                                        ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ Python environment      │ [✓] Python 3.14                               │
│ Binary: nmap            │ [✓] /opt/homebrew/bin/nmap                    │
│ Binary: syft            │ [✓] /opt/homebrew/bin/syft                    │
│ Binary: semgrep         │ [✗] [QRK-INSTALL-008] `semgrep` binary not…   │
│ Compliance freshness    │ [✓] all frameworks within freshness window    │
│ QRAMM module            │ [✓] QRAMM module available                    │
│ Database (quirk.db)     │ [✓] DB at ./quirk-output/quirk.db reachable   │
│ Configuration           │ [✓] ./config.yaml parses cleanly              │
│ Network connectivity    │ [✓] DNS lookup succeeded for example.com      │
│ Dashboard process       │ [!] Dashboard unreachable at 127.0.0.1:8512   │
└─────────────────────────┴───────────────────────────────────────────────┘
$ echo $?
1
```

(In the example above, `semgrep` is missing — a non-informational failure that
exits 1. Real failure cells carry the full error code and a `Fix:` hint, and wrap across
several lines; they are truncated here.)

---

## 7. Compliance Map Maintenance

QU.I.R.K. ships a `COMPLIANCE_MAP` in `quirk/compliance/__init__.py` that joins
finding titles to PCI-DSS 4.0.1, HIPAA (45 CFR §164.312), FIPS 140-3, SOC 2 and
ISO 27001:2022 controls.
Regulators publish revisions on their own cadences; this runbook documents how
QU.I.R.K. maintainers keep the map current and how operators can verify freshness on
demand.

### 7.1 Quarterly review checklist

1. Run `quirk compliance status` and confirm every framework's `Last Verified` date is
   within the last 90 days (the maintainers' quarterly target; the CI gate in §7.3 only
   fails past 365 days).
2. Visit each publisher URL (table below) and check for newly published revisions.
3. If a revision exists, follow §7.4 "Upgrade path".
4. If no revision exists but `last_verified` is older than 90 days, update
   `last_verified` to today only after re-reading the current source — the date attests
   that someone did, and bumping it to clear a failing gate without re-reading is not a
   re-verification.
5. Run `pytest tests/test_compliance_schema.py tests/test_compliance_freshness.py
   tests/test_compliance_title_join.py` — all green.
6. Commit and push.

### 7.2 Source URLs to monitor

| Framework | Publisher | Monitor URL |
|-----------|-----------|-------------|
| PCI-DSS | PCI Security Standards Council | https://www.pcisecuritystandards.org/document_library/ |
| HIPAA 45 CFR §164.312 (publisher landing) | HHS / ECFR | https://www.hhs.gov/hipaa/for-professionals/index.html (answers HTTP 403 to non-browser clients; open it in a browser) |
| HIPAA 45 CFR §164.312 (canonical regulation text) | HHS / ECFR | https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164 |
| FIPS 140-3 | NIST CSRC | https://csrc.nist.gov/publications/fips |
| SOC 2 (Trust Services Criteria) | AICPA | https://www.aicpa-cima.com/resources/landing/aicpa-trust-services-criteria |
| ISO 27001:2022 | ISO / national body | https://www.iso.org/standard/27001 (answers HTTP 403 to non-browser clients; open it in a browser) |

### 7.3 How to detect drift

QU.I.R.K. ships several CI gates that fail the build before stale data ships to a
customer:

- **`tests/test_compliance_freshness.py`** — fails when any entry's `last_verified` is
  older than `STALENESS_THRESHOLD_DAYS` (currently 365 days; defined in
  `quirk/compliance/__init__.py`). This is the 12-month staleness gate (COMPLY-08).
- **`tests/test_compliance_schema.py`** — fails when any entry is missing `framework`,
  `control`, `version`, `last_verified`, or `source_url`.
- **`tests/test_compliance_title_join.py`** — fails when an emitted finding title is not
  in `COMPLIANCE_MAP` or `UNMAPPED_TITLES`. The check runs strict: a new finding title that
  is neither mapped nor listed with a reason fails the build.
- **`tests/test_compliance_cli.py`** — smoke for `quirk compliance status` (text +
  JSON).
- **`tests/test_compliance_report_section.py`** — verifies the HTML report's "Compliance
  Summary" section.

Operators can run `quirk compliance status` ad hoc before customer engagements to
print per-framework version, `last_verified` date, and `source_url`:

```bash
# Default text format
quirk compliance status

# JSON format (machine-readable; useful in CI)
quirk compliance status --format json
```

### 7.4 Upgrade path: PCI-DSS 4.0.1 → 4.1 (worked example)

1. When PCI SSC publishes a revision of PCI-DSS (this example assumes a v4.1; the map
   currently carries 4.0.1), it appears at
   https://www.pcisecuritystandards.org/document_library/.
2. Maintainer reviews the diff: control numbers may shift; requirement text may add
   new clauses.
3. Edit `quirk/compliance/__init__.py`:
   - Update the `_PCI_4_0_1_URL` constant — rename and re-point to the v4.1 PDF, or
     add a `_PCI_4_1_URL` alongside.
   - Update the `_pci()` helper — change `"version": "4.0.1"` → `"version": "4.1"`.
   - Update `_PHASE_49_VERIFIED` to today's ISO date. That constant is shared by the
     `_pci()`, `_hipaa()` and `_fips()` helpers, so bumping it re-dates all three
     frameworks: re-verify HIPAA and FIPS 140-3 first, or give the revised framework its
     own constant. SOC 2 and ISO 27001 use `_PHASE_52_VERIFIED`.
   - For any control numbers that moved (e.g. `4.2.1` → `4.2.2`): edit each affected
     `COMPLIANCE_MAP` entry's `_pci("X")` argument.
4. Run `pytest tests/test_compliance_schema.py tests/test_compliance_freshness.py
   tests/test_compliance_title_join.py` — confirm green.
5. Run `quirk compliance status` — confirm the new version and today's
   `last_verified` print.
6. Commit (e.g. `chore(compliance): upgrade PCI-DSS to 4.1`) and push; CI re-runs the
   full gate.

The same shape applies to HIPAA 45 CFR §164.312 revisions (edit `_HIPAA_164_312_URL`
+ `_hipaa()` helper) and FIPS 140-3 revisions (edit `_FIPS_140_3_URL` + the relevant
entries).

### 7.5 CMVP validated-modules cache

The CMVP attestation feed is a separate catalog, `quirk/compliance/cmvp_cache.json`, with
its own `last_verified` date and a 90-day staleness threshold
(`quirk/compliance/cmvp.py`). Re-verify it by reading its `source_url` (the NIST CSRC
validated-modules search page) and editing `last_verified` by hand; do not use
`quirk compliance cmvp refresh` for this. An earlier version of that command wrote an
empty algorithm list over the cache entries it could not parse (fixed from 5.15.0,
commit `a7cf302`), and a hand check is the only re-verification the date attests.

The cache is `schema_version` `1.1`. Every module carries two fields CSRC publishes per
certificate: `status` (`Active`, `Historical` or `Revoked`, in CSRC's own words) and
`sunset_date` (an ISO date for an Active certificate, `null` for the other two). The loader rejects
a module with a missing or unknown `status`, so a hand edit that drops one fails loudly instead of
quietly counting the certificate as current. Coverage in the CBOM and the reports counts **Active**
certificates only. A Historical certificate is shown, labelled "Historical (not a current
validation)", and is never counted; a Revoked certificate is shown nowhere.

**Re-verifying by hand.** Never run `quirk compliance cmvp refresh` against the shipped cache.
For each certificate in the cache, open its CSRC certificate page (the `source_url` of the
cache leads to the search page; each module's own certificate number leads to its page), compare the
module name, version, level, algorithms, `status` and sunset date with the cached entry, and edit
only the field that differs. Bump `last_verified` only after every certificate has been re-read in
that session; a partial read must leave the date alone.

**The sunset gate.** `tests/test_cmvp_freshness.py::test_cmvp_active_sunset_not_passed_freshness`
fails when an Active certificate carries a `sunset_date` earlier than today, because that
certificate has moved to Historical on CSRC even though the cache still calls it Active. When it
trips, re-read that certificate on CSRC, set its `status` to what CSRC now says (and `sunset_date`
to `null` unless it is still Active), and re-verify the rest of the cache before moving
`last_verified`.

`quirk compliance cmvp status` prints the freshness line with **Active** and **Historical**
columns, and `--format json` carries `module_count`, `active_module_count` and
`historical_module_count` next to the existing keys. An Active certificate whose
`sunset_date` has passed is left out of the Active count, named in
`lapsed_active_certificates` (with `lapsed_active_count`), and turns the verdict to
STALE (exit 1) until it is re-verified by hand as described above.

---

## 8. Distributed Sensor Deployment

*(Audience: operators deploying QU.I.R.K. across segmented enterprise networks where a single
scanner host cannot reach all segments. Two or more sensor nodes push their per-segment
findings to a shared console; the console merges them into one unified CBOM and one
quantum-readiness score.)*

**Architecture overview:**

```
[segment-a host]                 [console host]
  quirk sensor push ──────────→  quirk serve --host 0.0.0.0
                     HTTPS
[segment-b host]
  quirk sensor push ──────────→  (same console)
                                   │
                              quirk sensor merge
                                   │
                           one CBOM + one score
```

Each sensor is a standard `pip install "quirk-scanner[all]"` deployment. Sensors
communicate with the console over HTTPS (use an `https://` console URL) and authenticate each
push with their own per-sensor token (§8.1.1). Each push also carries an HMAC-SHA256
value made with a key the sensor generates locally at enrollment.
It also carries a second value, computed from the payload and the sensor's per-sensor token; the
console checks it.

### 8.1 Provision the console

Install QU.I.R.K. on the console host and start the server. The console must bind a
routable address so sensors can reach it over the network:

```bash
# Console host (Linux / macOS)
pip install "quirk-scanner[all]"

# Set the operator API token BEFORE starting the server. It protects the dashboard and
# the operator API; sensors do not use it (each sensor pushes with its own token, §8.1.1).
export QUIRK_API_TOKEN="<your-strong-random-token>"

# Start the server — bind to a specific interface or 0.0.0.0 for all interfaces.
# The console binds loopback by default; override for multi-host use.
quirk serve --host 0.0.0.0 --port 8512
```

> **Security note:** Do not expose the console port to untrusted networks without an
> HTTPS reverse proxy and IP allowlist in front of it. Set `QUIRK_API_TOKEN` to a
> strong random value before starting the server; `quirk serve` with neither this variable
> nor a `security.api_token` in the config it reads (`QUIRK_CONFIG_PATH`, else
> `./config.yaml`) runs with authentication disabled (appropriate only for local dev/testing). A config file that
> exists but cannot be read or parsed stops `quirk serve` (exit code 2) and makes protected `/api/*` routes
> answer 503 (`DASHBOARD-014`).
>
> As a guardrail, `quirk serve` **refuses to start** on a network-reachable
> interface when neither token is configured, unless you pass `--insecure` to
> explicitly acknowledge a token-less bind on a trusted, firewalled segment. When the
> console runs behind a reverse proxy, set `QUIRK_TRUST_PROXY` (default `127.0.0.1`)
> so per-IP rate limiting and the sensor IP allowlist see the real sensor address rather
> than the proxy's. For a **cloud-hosted console** (e.g. on Linode) with internal sensors
> pushing in, follow the hardened, end-to-end walkthrough in
> [`deployment-cloud-console.md`](deployment-cloud-console.md) and the ready-to-use
> files under [`deploy/`](../deploy/). To restrict which source addresses may push, set
> `QUIRK_SENSOR_IP_ALLOWLIST` (comma-separated IPs or CIDRs; unset allows any source),
> described in the [admin guide](admin-guide.md).

`quirk serve`, `quirk console enroll`, `quirk console revoke-sensor` and `quirk sensor
merge` all use the same console database: `QUIRK_DB_PATH` if set, otherwise
`./quirk-output/quirk.db` relative to the directory you run them from. One exception: if
that directory holds exactly one legacy database (`./quirk.db` or `./output/quirk.db`) and
no `./quirk-output/quirk.db`, they use the legacy file, and if it holds more than one of the
three they stop with a "Multiple QU.I.R.K. DBs found" error. Run them from the
same directory (or export `QUIRK_DB_PATH`) so a sensor enrolled with `quirk console enroll`
is known to the server that receives its pushes.

### 8.1.1 Per-sensor authentication model

Every sensor authenticates `POST /api/sensor/push` with its **own per-sensor
token** issued by `quirk console enroll`. The shared `QUIRK_API_TOKEN` is not accepted on
this route, and there is no dual-accept period. Builds from before 5.5.0 used that shared
token for pushes; the first PyPI release with the sensor commands is 5.5.0, which already
uses per-sensor tokens, so a PyPI install never had the shared-token model.

| Component | Role |
|-----------|------|
| `QUIRK_API_TOKEN` env var (or `security.api_token` in `config.yaml`) | Console's shared token; governs operator/dashboard auth, not sensor pushes |
| Enrollment token from `quirk console enroll` | **The per-sensor push credential.** Shown once; only its SHA-256 hash is stored in `sensor_tokens`. Place this raw value in `console_api_token` in `sensor.yaml` on the sensor host. |
| `console_api_token` in `sensor.yaml` | Must hold the sensor's per-sensor enrollment token (not the shared `QUIRK_API_TOKEN`) |

**Provisioning steps (per sensor host):**

1. On the **console host**, print the enrollment token for the sensor:
   ```bash
   quirk console enroll --segment <label>
   # → Bearer token: <per-sensor-token>  (copy now — shown once)
   # → sensor_id: <uuid>
   ```
2. On the **sensor host**, run `quirk sensor enroll` with that `sensor_id` and token
   (§8.2) so `sensor.yaml` carries both. The `sensor_id` must match: a push whose envelope
   `sensor_id` differs from the one the token belongs to is rejected with HTTP 403.
   ```yaml
   console_api_token: <per-sensor-token>   # written by --api-token, or edit it in by hand
   ```
3. If the raw enrollment token was lost, revoke and re-enroll:
   ```bash
   # Console host — revoke the old token
   quirk console revoke-sensor <sensor_id>
   # Re-enroll to mint a fresh token + new sensor_id
   quirk console enroll --segment <label>
   ```

The shared `QUIRK_API_TOKEN` still controls operator CLI and dashboard access. It is
unaffected by per-sensor push tokens.

### 8.2 Enroll each sensor

On the **console host**, provision a sensor row for each sensor. Each invocation without
`--sensor-id` creates a new `sensors` row in the console database and prints a
**per-sensor push token** to stdout (the generated `sensor_id` goes to stderr). This
token **IS** the push credential — place it in `console_api_token` in `sensor.yaml` on the
sensor host. It is shown once and never recoverable; only its SHA-256 hash is stored in
`sensor_tokens`.

```bash
# Console host — run once per sensor
quirk console enroll --segment <label>
# e.g.:
quirk console enroll --segment segment-a
# → Bearer token (copy now — shown once, never recoverable): <per-sensor-token>
# → sensor_id: <uuid>
quirk console enroll --segment segment-b
```

On each **sensor host**, run `quirk sensor enroll` with the `sensor_id` and the token
printed above. `--sensor-id` binds this sensor to the console-side row (without it
the sensor invents a random UUID that the token does not belong to, and every push is
rejected with HTTP 403), and `--api-token` writes the token into `console_api_token`:

```bash
# Sensor host — Linux / macOS
quirk sensor enroll https://<console-host>:8512 \
  --segment <label> \
  --sensor-id <sensor_id-from-quirk-console-enroll> \
  --api-token=<per-sensor-token-from-quirk-console-enroll>
# e.g.:
quirk sensor enroll https://console.corp:8512 \
  --segment segment-a \
  --sensor-id 022ca970-c50c-460e-9940-fdef9f29edce \
  --api-token=<per-sensor-token>
```

Write the token as `--api-token=<token>`, with `=`: a token that starts with `-` (about 1 in 64
minted by 5.28.2 or earlier) is otherwise read as a new option, and enroll fails with
`argument --api-token: expected one argument`.

To keep the token out of shell history, omit `--api-token` and edit `console_api_token`
into `sensor.yaml` by hand instead.

`quirk sensor enroll` never contacts the console. It checks the console URL (the host
must resolve; a private or loopback address needs `--allow-internal-console`, which is
remembered in `sensor.yaml` for later pushes; a console URL on the cloud-metadata address
`169.254.169.254` is refused). The console URL must use `https://` unless its host is loopback;
pass `--allow-insecure-console` to accept `http://` for another host (isolated lab networks). The
flag prints a warning and is remembered in `sensor.yaml` as `allow_insecure_console` (default
`false`), and `quirk sensor push` applies the same rule to an existing `sensor.yaml`: re-enroll
with an `https://` URL, or with the flag. `--allow-insecure-console` is separate from
`--allow-internal-console` (scheme versus address range). `quirk sensor enroll` then generates the sensor's HMAC key and writes `sensor.yaml`.
It prints no token of its own. Instead it prints one line to stderr: "Push credential: put the
token printed by `quirk console enroll` in console_api_token (or pass --api-token)." Enrol on the
console first and then on the sensor host, the same order the Sensors page shows when no sensor
is enrolled. Running
`enroll` again with the same `--sensor-id` leaves an existing `sensor.yaml` untouched.

If an existing `sensor.yaml` has the same field written twice, `enroll` refuses it with
`QRK-CONFIG-005`, exits `1` and leaves the file as it is; remove the repeated entry by hand and
run `enroll` again. A `sensor.yaml` that is malformed in any other way (for example, invalid
YAML) is replaced by a fresh enrollment, as before.

Enrollment writes `sensor.yaml` to the default platform config directory:
- **Linux:** `~/.config/quirk/sensor.yaml` (`$XDG_CONFIG_HOME/quirk/sensor.yaml` when that variable is set)
- **macOS:** `~/Library/Application Support/quirk/sensor.yaml` (`$XDG_CONFIG_HOME/quirk/sensor.yaml` when that variable is set)
- **Windows:** `%LOCALAPPDATA%\quirk\quirk\sensor.yaml`

The file stores the `sensor_id` (UUID), `segment` label, HMAC key, console URL, and the
`console_api_token` used to authenticate push requests.

Use `--config <path>` to place `sensor.yaml` at a custom location (useful in CI or when
running multiple sensors on the same host).

### 8.3 Push findings

On each sensor host, run a local scan and push the results to the console in a single
command:

```bash
# Sensor host
quirk sensor push
# With a custom scan config (recommended for enterprise targets):
quirk sensor push --scan-config /etc/quirk/sensor-scan.yaml
```

`quirk sensor push` runs a local scan using the target list in the scan config
(`--scan-config` defaults to `config.yaml` in the current directory),
serialises the findings into a zstd-compressed JSON envelope carrying an HMAC value made with the sensor's HMAC
key (the same payload `quirk sensor export-results` writes to a `.qpush` file, §8.6), and
delivers it to the console over HTTPS. Every scan row is pushed, including the coverage-skip ADVISORY rows that record a connector or scanner that was skipped or could not reach its targets, and the per-target rows with a coverage category (`invalid_input`, `scanner_error`, and the REST_FUZZ and OpenAPI degraded `missing_extra` rows). The envelope is push schema 1.2.0. The console still accepts 1.1.0 pushes from older sensors; those never carried the skip rows, so the merged view says that sensor's version does not report skipped surfaces (§8.4). The console responds HTTP 200 on success. If the
sensor was enrolled with `--allow-internal-console`, the local scan is also started with
`--allow-internal-targets`, so private-address targets in the segment can be scanned.

The push is retried up to 5 attempts with exponential backoff on connection errors,
timeouts and HTTP 5xx responses. Its exit code tells a scheduler what happened: `0`
delivered (HTTP 200) or already accepted (HTTP 409), `1` `sensor.yaml` missing or invalid,
`2` rejected by the console with a 4xx status, `3` console unreachable, `4` any other
push failure, `5` the local scan failed and nothing was pushed. In the `2`, `3` and `4`
cases the payload is spooled. In the `5` case the push stops before it sends, spools or
re-sends anything, and prints an `ERROR` line with the scan's exit code that ends
`nothing was pushed`, so a failed scan never shows on the console as a current push. The console also
rejects a push whose `pushed_at` differs from its own clock by more than 15 minutes
(HTTP 422, `replay_window_exceeded`), so keep sensor clocks in sync.

If the console is temporarily unreachable, the payload is spooled to
`user_data_dir("quirk")/spool/` (Linux `~/.local/share/quirk/spool/`, macOS
`~/Library/Application Support/quirk/spool/`) and re-sent first-in first-out at the start
of the next invocation. The spool keeps at most 100 files or 500 MB; beyond that the
oldest payloads are evicted with a warning.

### 8.4 Merge into a unified CBOM

On the **console host**, run the merge after all sensors have pushed:

```bash
# Console host
quirk sensor merge

# Optional flags:
quirk sensor merge --stale-days 7       # ignore sensors silent > 7 days (default 30)
quirk sensor merge --db /path/to/quirk.db --config /path/to/config.yaml   # another console's database and its config
quirk sensor merge --config /etc/quirk/config.yaml   # console config whose calibration scores the merge
```

The merged score uses the console's `intelligence` calibration from `--config`, else the
console server's own config: `QUIRK_CONFIG_PATH`, else `./config.yaml` (the same working directory
whose `./quirk-output/quirk.db` is the default database). `./config.yaml` is used only when the
database is also this directory's default: with `--db` or `QUIRK_DB_PATH` naming another database
and neither `--config` nor `QUIRK_CONFIG_PATH`, the merge prints a warning naming `--config` and
records the calibration as not recorded. With no readable config, the merge is
scored as `balanced` and shows "Calibration not recorded for this scan; scored as balanced."
Only the config's `intelligence:` block is read: a console config.yaml with just `intelligence:`,
`security:` and `console:` is enough. A `--config` file that is missing, unreadable or not a
console config (a `sensor.yaml`, recognised by its `sensor_id`, `hmac_key`, `console_api_token`
or `console_url` keys) stops the command with exit status 2 before anything is merged.

`quirk sensor merge` has no output-directory flag: the CBOM files are written next to the
console database. It re-runs `compute_readiness_score()` and `build_cbom()` over the
console's own latest local scan session (`CryptoEndpoint` rows with no sensor) plus **every
endpoint from each sensor's latest push**. A sensor that pushed many endpoints contributes
all of them to the merged CBOM and score. Rows that sensors ingested before this release carry
no push marker, so for those the merge falls back to the rows within five minutes of that
sensor's newest row. Local scan rows are unchanged. The merge produces:

- One merged CBOM (`cbom-<YYYYMMDDTHHMMSS>.cdx.json` + `cbom-<YYYYMMDDTHHMMSS>.cdx.xml`)
- One unified quantum-readiness score
- A `coverage_warning` if any enrolled sensor is overdue, meaning it has not pushed within
  twice its expected cadence (`expected_cadence_minutes`, default 1440). Sensors silent
  for longer than `--stale-days` are treated as decommissioned and left out of the warning.

**Calibration of the merged score.** The merge scores with the console's calibration, read when
the merge runs: `intelligence.profile` and `intelligence.calibration_overrides` from `--config`,
else the file named by `QUIRK_CONFIG_PATH`, else `./config.yaml`, as the console server and the
automatic merge resolve it (see `docs/configuration.md`, "The merged (multi-sensor) view uses the console's
calibration"). The calibration is recorded with the merge and used for the overall score, every
segment gauge and every dashboard view that includes pushed sensor rows (the headline with or
without a selected segment, even when its five-minute window also holds a local scan's rows,
History, Trends and Compare), so editing the console config later does not change a
merge already recorded. A merge recorded before this release is scored `balanced` and the page
says "Calibration not recorded for this scan; scored as balanced." There is no merged-view
notification; the scheduled-scan notification covers single scans only.

A past sensor session is scored with the first merge whose time is at or after that session's last
scan, not the newest merge. A session pushed after the newest merge reads balanced with the same
"Calibration not recorded" note until a merge covers it; its score then moves once and the note
goes. The automatic merge waits for all sensors by default and air-gap imports never merge on their
own, so expect this between a push and the next merge. See `docs/report-interpretation.md` §3.6.

**Skipped surfaces in the merged view.** Coverage-skip rows pushed by sensors (push schema 1.2.0)
are kept in the merge but never count as endpoints and do not change the score. The Executive
page lists them under **Skipped surfaces (not scanned)**, one line per skipped surface: the sensor
that skipped it, the host or scanner, the reason and the
segment. A sensor whose latest push used an older schema is listed as "Sensor version does not
report skipped surfaces", so an older sensor never reads as having skipped nothing. Upgrade
sensors to get the list. A connector skip reads, for example,
`sensor-a — db_scanner — failed or no target answered (segment dmz-east)`. Per-sensor phase records and a merged coverage or confidence summary are
not shown yet.

**Air-gapped results can be imported in any order.** The console orders each sensor's pushes by
scan time: the latest finding time in the file, or the file's push time when it has no findings.
An older `.qpush` file imported after a newer one never replaces it as that sensor's latest push,
and the same holds for a late HTTPS push. Receipt time breaks ties, and it also orders pushes
received before this release, which carry no scan time (the `sensor_pushes.scanned_at` column is
added in place by the server at start-up or by `quirk db migrate`, and existing rows are not
backfilled). A sensor's "last seen" still means the last time the console received anything from it.

With no endpoints at all (no sensor has pushed), the command prints `Score: None (None)` and
writes no CBOM. Its warning names any sensor enrolled within the last `--stale-days` days
that has not pushed as overdue; with no such sensor it reads "No endpoints found".

**MERGE-03 behaviour:** If two or more sensors scanned the same logical hostname and port
(e.g. `crypto.internal:443` appearing in both a DMZ and a PCI segment), the CBOM will
contain **one component per sensor** — distinct by `sensor_id` — not a de-duplicated
single entry. The CBOM builder embeds the `sensor_id` in the `bom_ref` of each host:port
component (for example `crypto/certificate/<sensor_id>:crypto.internal:443`), which is the
correct model for segmented networks where the same address exists in multiple security
zones.

The dashboard's **Sensors** page (`/sensors`) lists every enrolled sensor with its segment,
version and last push time, and a status of `current`, `stale` (no push within twice its
expected cadence) or `unknown` (never pushed). The **Executive** page shows the latest
merge's coverage warning when a sensor did not contribute, and a score gauge for each
segment. The gauges are recomputed from the current sensor rows each time the page loads
(from every endpoint of each sensor's latest push), not read back from the stored merge.

### 8.5 Windows sensor installation

QU.I.R.K. sensors run on Windows with no additional configuration beyond the standard
Python install.

**Prerequisites:** Python 3.10 to 3.14 for Windows (the package declares `requires-python >=3.10,<3.15`; CI exercises the Windows sensor on Python 3.11), available from https://www.python.org/downloads/

**Install:**

```powershell
# PowerShell (run as the service account that will run the sensor)
pip install "quirk-scanner[all]"
```

**Enroll and push (PowerShell):**

```powershell
# Enroll (one-time)
quirk sensor enroll https://<console-host>:8512 `
  --segment segment-windows `
  --sensor-id <sensor_id-from-quirk-console-enroll> `
  --api-token=<per-sensor-token-from-quirk-console-enroll>

# sensor.yaml written to: $env:LOCALAPPDATA\quirk\quirk\sensor.yaml

# Push findings
quirk sensor push --scan-config C:\quirk\sensor-scan.yaml
```

**`sensor.yaml` path on Windows:** `%LOCALAPPDATA%\quirk\quirk\sensor.yaml`
(resolved via `platformdirs.user_config_dir("quirk")` at runtime, which on Windows is the
per-user local application-data folder with the application name repeated as the author folder).

**SIGTERM note:** The QU.I.R.K. scheduler uses `signal.SIGTERM` for graceful shutdown on
Linux/macOS but guards it with `sys.platform != 'win32'` (`quirk/cli/scheduler_cmd.py`).
On Windows, stop it with Ctrl+C instead of SIGTERM.

**nmap dependency:** `nmap` is used only when nmap discovery is selected: `--discovery nmap`
(which the dashboard passes for its nmap and wide port-scope options), or a yes to the
`quirk wizard` nmap prompt, whose default is yes. The default built-in discovery of a
`--config` scan needs no `nmap` binary. If you use it, download the Windows
installer from https://nmap.org/download.html and confirm `nmap.exe` is accessible on `PATH`:

```powershell
nmap --version
```

### 8.6 Air-gap path (offline sensor → console)

For sensors with no network path to the console, use file-based export/import:

```bash
# Sensor host (no console connectivity)
quirk sensor export-results
# → writes <sensor_id>-<payload_id>.qpush to the current directory (or the --output directory)
```

`export-results` takes the same `--scan-config` as `push`. If the local scan fails it exits
`5`, prints an `ERROR` line that ends `nothing was exported`, and writes no `.qpush` file.

Transfer the `.qpush` file to the console host via USB, secure file share, or any
out-of-band channel, then import:

```bash
# Console host
quirk console import-results /path/to/<sensor_id>-<payload_id>.qpush
```

The console decompresses the envelope, checks its required fields, rejects a `payload_id`
it has already imported (a second import of the same file exits with status 1 and ingests
nothing), and ingests the findings. The sensor must already be enrolled on the console
(`quirk console enroll --sensor-id <uuid>`, §8.2) or the import fails. Move the `.qpush` file
over a channel you trust. Run `quirk sensor merge` afterwards to produce the unified CBOM.

A sensor enrolled without `--api-token` still exports, and `export-results` prints a WARNING;
add `console_api_token` to its `sensor.yaml` so the console can check its files.
Once that sensor has sent a current-version push, the console refuses its files that lack the
per-sensor push value. Files from a sensor with no enrollment token on record are refused: enroll it
again as a new sensor (`quirk console enroll`, then `quirk sensor enroll` with the new id and
token). Files it already exported under the old id are not imported. To refuse such files from every sensor, turn on
**Require current sensor pushes** in Server Settings (the **Sensor pushes** section).

---

### 8.8 Windows sensor deployment (zip + Scheduled Task)

*(5.5.1 and later — frozen binary; no Python required on the sensor host)*

For Windows sensor hosts where a Python runtime is not available (or not desired),
download the pre-built `quirk-windows-<version>.zip` asset from the [GitHub Release](
https://github.com/0xD1g5/QU.I.R.K/releases) for your target version. Most releases from
5.5.1 on carry one (5.11.0 does not), and the version in the file name does not always
match the release tag, so take the asset attached to the release you want. The zip bundles
the frozen `quirk.exe` onedir executable together with `install.ps1`, `uninstall.ps1`,
and a `sensor.sample.yaml` reference config — no Python install required on the sensor
host.

#### Unsigned binary notice

The zip asset is **NOT Authenticode-signed**: the `quirk.exe` in the 5.25.0 asset has no
signature, and Authenticode signing is deferred. Windows SmartScreen or your endpoint
protection may therefore warn when you run `install.ps1` or `quirk.exe` for the first
time; approve it according to your organisation's policy. Operators who require signed
binaries should build from source until Authenticode signing is implemented.

#### Prerequisites

- **PowerShell 5.1+** (built in to Windows 10/11 and Windows Server 2016+). The examples
  below use `pwsh` (PowerShell 7); with the built-in Windows PowerShell run
  `powershell -File install.ps1 ...` instead.
- An enrollment token and `sensor_id` issued by `quirk console enroll` on the console host.
  See §8.1.1 for how to provision per-sensor push credentials via
  `quirk console enroll --segment <label>`.
- A scan config for the sensor: a QUIRK `config.yaml` with `assessment`, `scan`, `targets`
  and `output` that names the targets this sensor scans.
- Network access from the Windows host to the QUIRK console on its listen port
  (default 8512).

#### Install

1. Download `quirk-windows-<version>.zip` from the GitHub Release and unpack it:

   ```powershell
   Expand-Archive -Path quirk-windows-<version>.zip -DestinationPath C:\quirk-install
   cd C:\quirk-install
   ```

2. Run `install.ps1`. The installer copies the bundle to
   `%LOCALAPPDATA%\Programs\QUIRK` (**no admin elevation required**), runs
   `quirk.exe sensor enroll` to write the sensor config (this does not contact the
   console), tightens the sensor config ACL to the current user, copies your scan config
   next to it as `config\scan-config.yaml` (same ACL), and registers a daily Scheduled Task
   named **"QUIRK Sensor Push"** that runs
   `quirk.exe sensor push --config "<sensor.yaml>" --scan-config "<scan-config.yaml>"`
   with both paths absolute, on the chosen cadence.

   Mandatory parameters:

   | Parameter | Description |
   |-----------|-------------|
   | `-ConsoleUrl` | Base URL of the QUIRK console (e.g. `https://quirk.example.com` or `https://10.0.0.5:8512`). |
   | `-EnrollmentToken` | Per-sensor opaque Bearer token from `quirk console enroll`. Passed directly to `quirk.exe sensor enroll --api-token`; never echoed to console or logs. |

   Required on a first install (a reinstall after `uninstall.ps1 -KeepConfig` reuses the kept
   values when you omit them):

   | Parameter | Description |
   |-----------|-------------|
   | `-SensorId` | The `sensor_id` that `quirk console enroll` printed with the token (a UUID). Passed to `quirk.exe sensor enroll --sensor-id`, so the console accepts this sensor's pushes. Omitted, the installer reuses the `sensor_id` in a kept `sensor.yaml`; with neither it refuses (`No sensor id: pass -SensorId ...`) rather than write a random id the console would reject with HTTP 403. |
   | `-ScanConfig` | Path to the scan config the scheduled push scans with. Copied to `%LOCALAPPDATA%\Programs\QUIRK\config\scan-config.yaml`, and the task passes that absolute path as `--scan-config`. Omitted, a kept `scan-config.yaml` is reused; with neither the installer refuses (`No scan config: pass -ScanConfig ...`). Its `output.db_path` must be relative: the push reads the scan DB from its temp output directory, and a scan that leaves none there exits 5 without pushing. |

   Optional parameters:

   | Parameter | Default | Description |
   |-----------|---------|-------------|
   | `-Segment` | `"windows"` | Network segment label written to the sensor config. |
   | `-Time` | `"03:00"` | Daily trigger time for the Scheduled Task (HH:MM format). |
   | `-AllowInternalConsole` | *(switch)* | Pass to allow the sensor to reach a console on a private/RFC1918 address (on-prem or lab). |
   | `-AllowInsecureConsole` | *(switch)* | Pass to accept an `http://` console URL for a non-loopback host (isolated lab networks); passes `--allow-insecure-console` to enroll. |

   Example — production console:

   ```powershell
   pwsh -File install.ps1 `
     -ConsoleUrl https://quirk.example.com `
     -EnrollmentToken <per-sensor-token> `
     -SensorId <sensor-id-from-console-enroll> `
     -ScanConfig C:\quirk\sensor-scan.yaml
   ```

   Example — on-prem lab console on a private IP, custom cadence and segment:

   ```powershell
   pwsh -File install.ps1 `
     -ConsoleUrl https://10.0.0.5:8512 `
     -EnrollmentToken <per-sensor-token> `
     -SensorId <sensor-id-from-console-enroll> `
     -ScanConfig C:\quirk\sensor-scan.yaml `
     -AllowInternalConsole `
     -Time 02:00 `
     -Segment corp-windows
   ```

   After `install.ps1` completes, the sensor is installed at
   `%LOCALAPPDATA%\Programs\QUIRK\quirk\quirk.exe` and the sensor config is written to
   `%LOCALAPPDATA%\Programs\QUIRK\config\sensor.yaml`. The config file is ACL-restricted
   to the current user immediately after enrollment.

   A sensor installed by an older `install.ps1` (one without `-SensorId` and `-ScanConfig`)
   may hold a random `sensor_id` and a task with no `--scan-config`. Its pushes are then
   rejected with HTTP 403, or, from this release on, stop with exit code `5` because the
   local scan has no config. Re-run the current `install.ps1` with `-SensorId` and
   `-ScanConfig` to repair it; pass `-SensorId` even after `uninstall.ps1 -KeepConfig` if the
   kept `sensor_id` is not the one the console issued.

#### Scheduled Task

`install.ps1` registers a Windows Scheduled Task named **"QUIRK Sensor Push"** that runs
`quirk.exe sensor push` daily at the configured time under the current user account
(**no admin elevation** — `RunLevel Limited`). To inspect or manage the task:

```powershell
# Confirm the task exists and its next run time
Get-ScheduledTask -TaskName "QUIRK Sensor Push" | Get-ScheduledTaskInfo

# Disable the task (without removing it)
Disable-ScheduledTask -TaskName "QUIRK Sensor Push"

# Run the push immediately (outside the schedule)
& "$env:LOCALAPPDATA\Programs\QUIRK\quirk\quirk.exe" sensor push `
    --config "$env:LOCALAPPDATA\Programs\QUIRK\config\sensor.yaml" `
    --scan-config "$env:LOCALAPPDATA\Programs\QUIRK\config\scan-config.yaml"
```

#### Uninstall

Run `uninstall.ps1` from any working directory (it does not need to be in the unpack
root — it always targets `%LOCALAPPDATA%\Programs\QUIRK`):

```powershell
# Full removal — unregisters the Scheduled Task and removes all installed files
pwsh -File uninstall.ps1

# Preserve the sensor config (re-install without re-enrolling)
pwsh -File uninstall.ps1 -KeepConfig
```

`-KeepConfig` removes the binary bundle but leaves `%LOCALAPPDATA%\Programs\QUIRK\config\`
(`sensor.yaml` and `scan-config.yaml`) intact. A later `install.ps1` run without `-SensorId`
or `-ScanConfig` reuses the kept `sensor_id` and scan config, and `sensor enroll` keeps the
existing `sensor.yaml` (token and HMAC key included) because its `sensor_id` matches.
Pass the same `-ConsoleUrl`, `-EnrollmentToken`, `-Segment` and `-Allow*` switches as the
original install: if any of them differs from the kept `sensor.yaml`, `sensor enroll`
refuses (exit 1), names the settings that were not applied, and the install stops. To
move the sensor to a new console or a new token, delete the kept
`config\sensor.yaml` and re-run `install.ps1` with `-SensorId`.

#### Security note — sensor config at rest

The sensor config file (`%LOCALAPPDATA%\Programs\QUIRK\config\sensor.yaml`) holds the
per-sensor push credential (`console_api_token`). `install.ps1` tightens its ACL to
grant **Read + Write to the current user only** immediately after enrollment. Do not
commit or share this file. If the token is compromised, revoke it on the console host
and re-enroll:

```bash
# Console host
quirk console revoke-sensor <sensor_id>
quirk console enroll --segment <label>
```

Then re-run `install.ps1` on the Windows host with the new enrollment token and pass the new `sensor_id` as `-SensorId`.

---

### 8.9 Automatic Merge

*(5.5.0 and later)*

When every enrolled (non-revoked) sensor has pushed its latest results, the console can
merge them automatically — eliminating the need to run `quirk sensor merge` manually in
the common deployment case.

#### Default behaviour

Auto-merge is **ON by default**. After each successful `POST /api/sensor/push`, the
console re-evaluates the trigger condition. When it is satisfied, a merge runs in the
background via a FastAPI `BackgroundTask` after the push response is already sent —
so push latency is unaffected and a merge failure can never block or roll back a
sensor push (AUTOMERGE-02).

#### Disabling auto-merge

Add the `console.auto_merge` block to your console `config.yaml`. Set `enabled` to
`false` for explicit manual-only control:

```yaml
console:
  auto_merge:
    enabled: false          # set to false to require manual 'quirk sensor merge'
    trigger_condition: all-sensors-in
    # cadence_window_minutes: 1440
```

The toggle is read at evaluation time (per push). Changing the setting takes effect on
the next push; any in-flight pushes or merge tasks that have already started are
unaffected. The console process reads the file named by the `QUIRK_CONFIG_PATH`
environment variable, or `./config.yaml` in its working directory when that is unset; if
the file is absent or unreadable the defaults apply (enabled, `all-sensors-in`).

#### Trigger conditions

`trigger_condition` selects how the console decides it is time to merge. Two values are
available:

**`all-sensors-in`** (default)

The merge fires once every sensor that still has an unrevoked token has pushed at least
once and the newest push is later than the latest `MergeRun`. This is the safest choice for
fixed-fleet deployments — you get a full-coverage CBOM as soon as the whole fleet has
reported. Revoked sensors are excluded from the "all in" set
(Phase 113 `revoked_at`), so revoking a decommissioned sensor does not block the merge.

**`cadence-window`**

The merge fires when the elapsed time since the last `MergeRun` reaches a configured
window (or immediately when no merge has run yet). The push that crosses the window
boundary triggers the merge with whatever has arrived at that moment. Sensors that are
overdue (never pushed, or no push within twice their expected cadence) are listed in the
merge run's `coverage_warning`, which the dashboard Executive page shows; a sensor silent
for more than 30 days is treated as decommissioned and left out. This mode suits deployments where not all
sensors push on the same cadence or where time-bounded merges are preferred over
full-coverage guarantees.

Set the window explicitly with `cadence_window_minutes` (integer, minutes). If omitted,
the console uses the `expected_cadence_minutes` of the first enrolled sensor (1440 — 24
hours — for every sensor enrolled with `quirk console enroll`).

```yaml
console:
  auto_merge:
    enabled: true
    trigger_condition: cadence-window
    cadence_window_minutes: 720    # merge on the first push 12+ hours after the last merge
```

#### Idempotency and duplicate merges

The `scanned_at` timestamps on sensor findings are never rewritten by a merge. The
background task re-checks, before merging, whether a `MergeRun` already covers the latest
push and does nothing if so, so near-simultaneous pushes normally coalesce to one merge.

#### Reading auto-merge outcomes

Every auto-merge writes an `IntegrationDelivery` audit row:

| Field | Success value | Failure value |
|-------|--------------|---------------|
| `destination` | `auto_merge` | `auto_merge` |
| `status` | `ok` | `failed` |
| `error_summary` | *(empty)* | Sanitised error message |

Query it directly in SQLite (the dashboard does not display these rows):

```sql
SELECT destination, status, error_summary, attempted_at
FROM integration_deliveries
WHERE destination = 'auto_merge'
ORDER BY attempted_at DESC
LIMIT 10;
```

A `status='failed'` row means the merge raised an exception after the sensor push
response was already sent — the push data is safe and fully ingested. Check the console
log (`logger.warning` is emitted alongside the audit row) to diagnose the merge failure,
then run `quirk sensor merge` manually to retry.

#### Manual merge is unchanged (AUTOMERGE-03)

The `quirk sensor merge` command remains available — the
same Option-A union CBOM, `coverage_warning`, and sensor-local `scanned_at`. Auto-merge
and manual merge call the same underlying `merge_scan()` function. Operators who need
explicit control, scripted post-push merge verification, or a one-off merge after
enabling `all-sensors-in` with auto-merge disabled can always run:

```bash
quirk sensor merge
# Or with custom options:
quirk sensor merge --stale-days 7 --db /var/quirk/quirk.db --config /etc/quirk/config.yaml
```

---

### 8.7 All-configurations / settings reference (999.59)

This section covers the per-scanner timeouts, the output paths and the sensor identity
fields of a scan (999.59). Other sensor settings are documented where they are used: the
`console.auto_merge` block in §8.9, `QUIRK_SENSOR_IP_ALLOWLIST` in §8.1, and the
`sensor.yaml` written by `quirk sensor enroll` in §8. For the full single-host config reference see
[`docs/configuration.md`](configuration.md).

#### `scan.timeouts.*` — per-scanner timeout knobs

Set in `config.yaml` under the `scan.timeouts` block. All values are in seconds.

| Key | Default (s) | Scanner |
|-----|-------------|---------|
| `scan.timeouts.tls_seconds` | 6 | TLS / sslyze |
| `scan.timeouts.ssh_seconds` | 6 | SSH |
| `scan.timeouts.jwt_seconds` | 10 | JWT / API |
| `scan.timeouts.container_seconds` | 120 | Container (Syft) |
| `scan.timeouts.source_seconds` | 300 | Source code (Semgrep) |
| `scan.timeouts.dnssec_seconds` | 10 | DNSSEC |
| `scan.timeouts.saml_seconds` | 10 | SAML |
| `scan.timeouts.kerberos_seconds` | 10 | Kerberos |
| `scan.timeouts.vault_seconds` | 10 | HashiCorp Vault |
| `scan.timeouts.db_connect_seconds` | 5 | Postgres / MySQL |
| `scan.timeouts.broker_seconds` | 10 | Kafka / RabbitMQ / Redis |
| `scan.timeouts.email_seconds` | 10 | Email (SMTP / IMAP / POP3) |
| `scan.timeouts.fingerprint_seconds` | 4 | Fingerprint probe |
| `scan.timeouts.default_seconds` | 5 | Fallback for unlisted scanners |

These are the values used when a key is absent. The `fingerprint_seconds` default of 4
is the `standard` scan profile's value (`quick` 3, `deep` 6); the others do not change
with the profile. `dnssec_seconds`, `saml_seconds` and `kerberos_seconds` are all read: the DNSSEC
and SAML timeouts are per-target deadlines, and a Kerberos target can take up to 4 x
`kerberos_seconds` in total (see the DNSSEC and Kerberos scanner sections).

See [`docs/timeout-retry-audit.md`](timeout-retry-audit.md) for retry policies and jitter.

#### `output.directory` — report output path

```yaml
output:
  directory: "./quirk-output"   # relative to CWD or absolute
  db_path: "./quirk-output/quirk.db"
```

`output.directory` and `output.db_path` are both required keys of a scan config (the
interactive wizard proposes `quirk-output` and `quirk-output/quirk.db`). All scan outputs
(HTML/PDF/DOCX reports, `cbom-<stamp>.cdx.json` and `.cdx.xml`, `findings-<stamp>.json`,
`executive-summary-<stamp>.md`, `technical-findings-<stamp>.md`,
`intelligence-<stamp>.json`) land in `output.directory`. On sensor nodes,
`quirk sensor push` runs the local scan with a temporary directory as its working
directory and discards it after the push, so a relative `output.directory` is deleted with
it; use an absolute `output.directory` if you want per-push artefacts retained on the
sensor host. Keep `output.db_path` relative and ending in `.db`: the push looks for the
scan database as `*.db` under that temporary directory, and a database anywhere else (or
named `*.sqlite`) is not found, so the push carries no findings.

#### Sensor identity fields in scan output

| Field | Location | Description |
|-------|----------|-------------|
| `sensor_id` | `CryptoEndpoint` DB column; embedded in the `bom_ref` of each host:port CBOM component | UUID minted by `quirk console enroll` and passed to the sensor with `quirk sensor enroll --sensor-id` (a random UUID if omitted); `nullable=True` (NULL = implicit local sensor, backward-compatible with scans from before sensors existed, i.e. before 5.5.0) |
| `segment` | `CryptoEndpoint` DB column | Network-segment label passed via `--segment` at enroll time; the Executive page shows a score gauge per segment of the latest merge |

These two fields are the differentiators for MERGE-03 — two findings with identical
`host:port` but different `sensor_id` values are intentional and correct; they represent
the same logical endpoint discovered independently in two network segments.

---

## 9. Hardware Scanning

Hardware scanning fingerprints network and infrastructure devices (switches, routers,
firewalls, load balancers, HSMs, management controllers), assigns CNSA 2.0 remediation
tiers, and annotates crypto-bridge topology. Two fingerprinting methods need no extra and
no flag: SSH-banner matching runs for every SSH endpoint a scan finds, and HTTP-management
probing follows for each one whose banner names no known vendor. The SNMP sweep, Modbus/TCP and BACnet/IP probing are opt-in and need
the `[hw]` extra; with `[hw]` installed, an SSH host those two methods leave unidentified also
gets an SNMP probe only when SNMP is on (§9.1). Operators who have not installed the `[hw]` extra and do not manage network
hardware can complete §1–§8 without interruption — the scanner runs cleanly with the
extra absent.

### 9.1 Enable SNMP Scanning

**Step 1 — Install the `[hw]` extra.**

```bash
pip install 'quirk-scanner[hw]'
```

This extra adds `pysnmp` and `sysdescrparser` (SNMP) and `pymodbus` and `bacpypes3`
(Modbus/TCP and BACnet/IP). See the §2.2 optional extras matrix for a full dependency list.

**Step 2 — Enable SNMP in your config.**

Add the following two keys under the `connectors:` block in `config.yaml` (the `--enable-snmp`
command-line flag turns the first one on without editing the file):

```yaml
connectors:
  enable_snmp: true          # default: false — must be explicitly set to opt in
  snmp_community: "public"   # SNMPv2c community string; default: "public"
```

Under `scan:` these keys do not load: the config loader rejects them with
`TypeError: ScanCfg.__init__() got an unexpected keyword argument 'enable_snmp'`. When
`snmp_community` is not set in the YAML, the `QUIRK_SNMP_COMMUNITY` environment variable
(which the dashboard's Connectors panel uses) supplies it; an explicit YAML value wins.

`enable_snmp` defaults to `false`. If you omit the key or leave it as `false`, the
scan runs cleanly with no error and the SNMP sweep of every scanned host does not run.
Devices fingerprinted from SSH banners or HTTP management pages still appear. With `[hw]`
installed, `enable_snmp: false` stops all SNMP traffic: neither the bulk sweep nor hardware
fingerprinting sends an SNMP probe, and the crypto-bridge ARP-table walk (§9.3) does not run.
With `enable_snmp: true`, hardware fingerprinting also probes each SSH host whose banner and
management page identified no vendor (SNMPv3 when a credential matches the host, otherwise
SNMPv2c with the configured community, which is `snmp_community` when you set it explicitly,
then the `QUIRK_SNMP_COMMUNITY` environment variable, then `public`), and records any vendor it
reads. Without `[hw]` no SNMP probe is sent.

**Step 3 — Run the scan.** The SNMP probe executes **after the TLS, SSH and PQC-probe phases
complete** and targets every unique host that produced a TLS, SSH or PQC-probe endpoint,
not just SSH hosts. No additional target list is required. Each probe uses the
`scan.timeouts.default_seconds` timeout (5 seconds unless you change it). A host that
hardware fingerprinting already probed over SNMP in the same scan is not probed again.

**SNMP phase record.** The sweep runs as its own scan phase, `snmp_scanning` (coverage label
"SNMP"), and always leaves one phase record: `ran`; skipped `disabled-by-config` ("enable_snmp
is false"); skipped `missing-extra` (`pysnmp` not installed, extras: hw); or skipped
`no-eligible-targets` ("no TLS, SSH or PQC host to sweep"). A host that does not answer and has
no hardware row creates no row. A host that already has a hardware row, for example one
fingerprinted from an SSH banner, is updated in place with the SNMP result, including `none`
when nothing answered.

**What QUIRK probes.** Three SNMP OIDs are queried per host:

| OID | Name | Purpose |
|-----|------|---------|
| `1.3.6.1.2.1.1.1.0` | `sysDescr` | Vendor and model string — primary parse target |
| `1.3.6.1.2.1.1.5.0` | `sysName` | Device hostname |
| `1.3.6.1.2.1.1.2.0` | `sysObjectID` | Enterprise OID — fallback vendor identification |

**Sample output.** Discovered hardware devices are summarised in the executive summary
(`executive-summary-<stamp>.md`) under a Hardware PQC Advisory heading; the per-device
rows are in the HTML and DOCX reports and on the dashboard's Hardware page:

```text
### Hardware PQC Advisory

> **Advisory only — not included in readiness score.** 3 hardware device(s) fingerprinted. Tier 1 (Replace by 2030): 1, Tier 2 (Firmware upgrade 2030–2033): 1, Tier 3 (Monitor; re-evaluate 2033+): 1, N/A (EOL before PQC migration window): 0. See full report for device-level detail.
```

For the full config-key reference (all `scan.*` defaults, type constraints, and
advanced options), see [`docs/configuration.md`](configuration.md).

---

### 9.1.1 SNMPv3 Auth+Priv Scanning (Phase 139)

QUIRK also supports authenticated, encrypted SNMPv3 scanning as an upgrade path alongside
the SNMPv2c community-string scanning above. SNMPv3 credentials are configured per-host, not
globally — a network may have a mix of v3-capable and v2c-only devices.

**Configure a v3 credential.** Add a `connectors.snmp_v3_credentials` entry keyed by host
(see `docs/configuration.md` for the full field reference). An entry keyed `default`
applies to every host that has no entry of its own. `auth_protocol` accepts `SHA`
(the default), `SHA224`, `SHA256`, `SHA384` or `SHA512`; `priv_protocol` accepts `AES`
(the default), `AES128`, `AES192` or `AES256`. Any other `auth_protocol` is rejected when
the config loads, and so is any other `priv_protocol` on an entry that sets `priv_key_env`
(an entry without a privacy key never uses its `priv_protocol`):

```yaml
connectors:
  snmp_v3_credentials:
    "192.168.1.1":
      username: "quirk-readonly"
      auth_key_env: "QUIRK_SNMP_AUTH_KEY"
      priv_key_env: "QUIRK_SNMP_PRIV_KEY"
      auth_protocol: "SHA256"
      priv_protocol: "AES256"
```

Set the referenced env vars, then run the scan exactly as in Step 3 above (`--enable-snmp`).
No secret CLI flags exist for v3 credentials — passphrases come only from config + the
environment, never from the command line.

**The v3 → v2c → none fallback ladder.** For each host, QUIRK attempts SNMP in this order:

1. **v3 attempted** — if a `snmp_v3_credentials` entry exists for the host, QUIRK probes with
   those USM credentials first.
2. **v2c fallback** — if v3 fails (wrong credentials) or the host offers a weaker protocol
   than requested, QUIRK falls back to the SNMPv2c community-string probe (§9.1) so the
   vendor/model identification can still succeed.
3. **none** — if neither v3 nor v2c gets a response, no vendor or model is identified from
   SNMP. A host that already has a hardware row has its SNMP column set when it is still
   unset (`none`, or `v3-failed-fell-back` / `v3-protocol-mismatch` when v3 was tried). A silent
   host with no row gets no row; only a host that answered gets a new device row on port 161.

Each outcome gets its own label rather than a generic "SNMP succeeded", with one known
exception: none. A v3 session is labelled by the level actually negotiated: `v3 auth+priv`,
`v3 authNoPriv` (authenticated, not encrypted) or `v3 noAuthNoPriv`, and the auth and priv
protocol names are listed only for the keys that were negotiated. Rows stored by earlier
versions may label an authNoPriv result `v3 noAuthNoPriv` and may list a priv protocol that was
not negotiated; they are not rewritten. See
`docs/report-interpretation.md` for the distinct labels this produces in reports and the
dashboard, including the important distinction between an intentional v2c-only scan and a
genuine v3 credential failure (`v3-failed-fell-back`).

### Per-scan reports vs the fleet-wide Hardware page (Phase 262)

A scan's own outputs list only the devices that scan found: the CLI report (and the PDF and DOCX
built from it), `/print`, Export PDF, the per-scan CBOM, the merged sensor CBOM (over its own
pushes) and the exposure-map hardware edges. The dashboard Hardware page is fleet-wide. Its
subtitle reads "Fleet-wide: every device with a successful observation on record, across all
scans. Not limited to the selected scan."

The page's device table has a "Last seen in scan" column right after Host:Port. Each row reads
"Scan" (with the scan's id), "Check-in", "Sensor push", or "Scan not recorded (before 5.33)".
The last label marks rows written before 5.33, which carry no scan key; they appear only on this
page, are kept, and are never backfilled. Purging them is an operator decision (the
`hardware_history_retention_days` clock still applies), not a feature. A device that is missing
from one scan's report but listed on the Hardware page was found by a different scan, a check-in
or a sensor push; the column says which. The page's lifecycle and vendor-trend cards are headed
"Fleet-wide recent lifecycle changes" and "Fleet-wide vendor PQC status trends". See
`docs/report-interpretation.md` §10.0 for the full per-scan and fleet-wide list.

---

### 9.2 CNSA 2.0 Remediation Tiers

Each hardware device fingerprinted from an SSH endpoint or by the Modbus/BACnet OT pass is
assigned a QU.I.R.K. remediation tier, and each tier carries a QU.I.R.K. post-quantum
migration planning window. A device found only by the SNMP probe, and every device re-probed by a check-in scan, goes
through the same derivation (EOL date first, then the tier rules below).

| Tier | Severity | Planning window | Meaning |
|------|----------|----------|---------|
| Tier 1 | HIGH | Replace by 2030 | No PQC upgrade path — device must be replaced |
| Tier 2 | MEDIUM | Firmware upgrade 2030–2033 | PQC firmware upgrade path exists |
| Tier 3 | LOW | Monitor; re-evaluate 2033+ | The catalog records PQC support (or the vendor is silent and the match is high confidence) |
| Tier N/A | INFO | EOL before PQC migration window | Device won't survive to the migration deadline |

The planning windows are QU.I.R.K.'s own migration targets, not NSA CNSA 2.0 deadlines; QU.I.R.K. does not ship CNSA 2.0 dates (see `quirk/scanner/pqc_deadlines.py`).

**How the tier is derived** (`quirk/scanner/hardware_tier.py`). A device whose EOL date is
before 2030-01-01 is Tier N/A, checked first. Otherwise a low or unknown fingerprint
confidence caps the tier at Tier 2 (Tier 3 only when the catalog says PQC is supported).
At medium or high confidence the catalog's `pqc_status` decides: `unsupported` is Tier 1,
`partial` is Tier 2, `supported` is Tier 3, and `vendor-silent` is Tier 3 at high
confidence and Tier 2 otherwise.

**Client-facing action.** When presenting findings: Tier 1 devices require an active
replacement plan — no firmware path exists, so budget and procurement lead time need to
be on the remediation roadmap before 2030. Tier 2 devices need a vendor firmware roadmap
conversation; coordinate with the vendor to confirm the PQC upgrade timeline and track
it as a dated commitment. Tier N/A devices should be documented in the client's
decommission plan rather than the remediation backlog — they will reach end-of-life
before the PQC migration window opens, so a replacement is already warranted on standard
refresh cadence.

> **Note:** Hardware devices appear in the CBOM and on the dashboard hardware panel, but
> are advisory-only — they do not affect the quantum-readiness score. CNSA tiers are
> informational findings that inform the remediation roadmap.

---

### 9.3 Crypto-Bridge Detection

A **crypto bridge** is a network topology where a PQC-capable gateway (e.g. a TLS
terminator or reverse proxy with hybrid-mode support) sits in front of a legacy backend
device that is itself still running quantum-vulnerable cipher suites. The gateway
mitigates the backend's exposure to the wider network, but the backend's own cipher
posture remains unremediated.

**`partial_only` — what it means and when it fires.** QUIRK flags a device with
`bridge_status: partial_only` when both a PQC-capable gateway and a legacy backend are
directly reachable on the same /24 subnet. QUIRK uses a proximity heuristic to detect
this condition: a `partial_only` assignment means both a PQC-capable device (with
`pqc_status: partial` or `supported`) and a legacy device (with `pqc_status:
unsupported`, `vendor-silent`, or `unknown`) appear within the same /24 subnet — a
proximity heuristic, not confirmed traffic-flow analysis. This is the answer to the
"how did you determine this?" question during client review.

**`upstream_mitigated` — SNMP-confirmed bridge evidence (Phase 140).** As of Phase 140,
`upstream_mitigated` is a reachable, evidence-gated status, not a reserved placeholder. It
is assigned when the sensor collects direct SNMP evidence from the PQC-capable gateway
itself: a bounded, credential-scrubbed walk of the gateway's `ipNetToMediaTable` (ARP
table, OID `1.3.6.1.2.1.4.22.1.2`) that lists the legacy backend's IP address. This is a
network-path signal, not active traffic tracing or packet-level flow confirmation — QUIRK
still does not perform active path verification (e.g. traceroute-style probing or traffic
inspection) to confirm data actually crosses the gateway.

The confirmation probe needs `enable_snmp` on, and never runs on an OT-only batch (one whose
devices were all found by the Modbus/BACnet probes). It is **targeted, not exhaustive** (D-03): it only runs against
devices the sensor's own scan batch has already pre-flagged as a `partial_only` gateway
candidate (a PQC-capable device sharing a /24 with a legacy backend in the same batch) —
it does not walk the ARP table of every SNMP-enabled device on every scan. It reuses the
same SNMPv3 USM transport introduced in Phase 139 (`§9.1.1` fallback ladder) when v3
credentials are configured for that host, falling back to v2c otherwise. Each walk is
bounded by both an overall wall-clock timeout and a hard cap on the number of ARP entries
collected, so a large or adversarial ARP table cannot turn the probe into a denial-of-service
vector. If the walk returns no entries, or the evidence doesn't list the legacy backend's
IP, the pair silently stays `partial_only` — QUIRK never promotes on subnet co-presence
alone, and never fails a scan because evidence wasn't collected.

Every device carrying SNMP-derived evidence gets a per-device audit trail: the raw
(IP, MAC) facts observed on the gateway's ARP table are stored (never the community string
or SNMPv3 passphrase) alongside a timestamp of when the evidence was collected, so an
operator can trace exactly what evidence justified the `upstream_mitigated` promotion.

**Action.** Both `partial_only` and `upstream_mitigated` findings do **not** reduce the
device's remediation requirement. The device still needs replacement or firmware upgrade
per its CNSA tier (see §9.2 above). The bridge annotation — at either status — is advisory
context about network topology; it is not a mitigation credit and should not be presented
to a client as one. `upstream_mitigated` is a stronger signal than `partial_only`, but it
still carries a mandatory caveat: "Based on SNMP-derived network-path evidence; not
independently confirmed by traffic inspection." (verbatim in the HTML and DOCX reports and
the dashboard `/hardware` tab; the executive summary carries an equivalent sentence). See
`docs/report-interpretation.md` §10.5 for the full rendering/badge contract across HTML,
PDF, DOCX, and the dashboard `/hardware` tab.

---

### 9.4 OT/ICS Fingerprinting (Modbus + BACnet, Phase 141)

> ## ⚠️ Risk Warning — Read Before Enabling
>
> **OT/ICS scanning is a materially different risk class than SNMP/SSH/HTTP hardware
> fingerprinting.** Industrial control gear — PLCs, RTUs, building-automation
> controllers — has a well-documented, industry-wide history of crashing, hanging, or
> otherwise misbehaving in response to even benign, read-only network queries. This is
> not a theoretical concern; it is the reason OT/ICS environments are conventionally
> scanned with far more caution than IT networks, if at all.
>
> **Obtain written authorization from the OT/ICS system owner before enabling
> `--enable-modbus` or `--enable-bacnet` against any production OT network.** QUIRK's
> read-only-only design and one-strike circuit breaker (below) reduce — but do not
> eliminate — this risk. Treat OT/ICS scanning as you would any other engagement
> requiring explicit, scoped, written client authorization, distinct from your general
> IT-network scanning authorization.

**What QUIRK probes.** Two independently-flagged, off-by-default protocols:

| Flag | Protocol | Port | What is sent |
|------|----------|------|---------------|
| `--enable-modbus` | Modbus/TCP | 502 (must be observed open) | A single FC 43/14 Read Device Identification request (Basic category — vendor/model/firmware strings only) |
| `--enable-bacnet` | BACnet/IP | 47808/UDP | A single directed-unicast Who-Is, followed by ReadProperty(model-name) and ReadProperty(firmware-revision) on the responding Device object |

Both flags default to `false` and must be explicitly set — QUIRK never probes Modbus or
BACnet unless the operator opts in. Modbus additionally requires port 502 to already be
observed open on the target (from the scan's own port-discovery phase) before the probe
fires at all; BACnet's single Who-Is/I-Am round trip is itself the confirmation signal
for this UDP-only protocol (there is no TCP-equivalent "confirmed open port" check for
UDP).

**Safety model.**

- **Read-only only.** Neither probe ever issues a write function/service code. Modbus
  sends only FC 43/14 (Read Device Identification); BACnet sends only Who-Is/I-Am
  discovery plus ReadProperty — no WriteProperty, no broadcast beyond the single
  directed-unicast Who-Is.
- **One request at a time per host.** QUIRK sends one Modbus probe and one BACnet probe per
  host per scan pass, never overlapping. Endpoints are fingerprinted in parallel, but a host
  with more than one SSH endpoint is probed once, and every endpoint of that host shares the
  result.
- **One-strike circuit breaker.** Any anomalous response — a timeout after contact was
  made, a malformed frame, a connection reset, or an exception — ends that probe on the
  spot and records "Probe aborted". There is no retry and no backoff, deliberately
  stricter than QUIRK's standard scan retry policy elsewhere. The Modbus and BACnet probes
  are independent of each other: an aborted Modbus probe does not stop the BACnet probe of
  the same host.
- **Short, dedicated timeout.** Both probes use a conservative default timeout (2s),
  shorter than QUIRK's general scan timeout, to minimize the time spent holding a
  connection open against fragile embedded devices.

**Enable the flags** (targets come from the config's `targets` block, or from `--targets-file`; there is no `--target` flag):

```bash
python run_scan.py --config config.yaml --enable-modbus --enable-bacnet
```

**Result labeling.** Every OT/ICS probe attempt resolves to one of five states, shown
distinctly in reports and the dashboard (never collapsed into a generic "scanned"/"not
scanned" binary):

| State | Meaning |
|-------|---------|
| Identified (Modbus / BACnet badge) | Vendor/model/firmware successfully read |
| No response | Nothing usable answered: for Modbus the TCP connection was never established (port closed or host unreachable); for BACnet no I-Am came back within the timeout |
| No match | A response was received but carried no usable vendor identity |
| **Probe aborted** | The one-strike circuit breaker fired — a real anomalous response, including a timeout after the Modbus connection opened or during the BACnet ReadProperty, or (Modbus only) an error response to the identification request; not "nothing happened" |
| Not attempted (em dash) | The flag was off, or (Modbus only) port 502 was never observed open |

The **"Probe aborted" state is operationally significant** — it tells the consultant the
device may be fragile or misbehaving and is worth a closer, more careful manual look,
rather than being silently indistinguishable from "no response." See
`docs/report-interpretation.md` for the full badge/column contract across the dashboard
and HTML/PDF/DOCX reports.

**Advisory-only.** Like all hardware fingerprinting signals (§9.1–§9.3), Modbus/BACnet
findings never affect the quantum-readiness score — they appear only in the advisory
hardware section of the report.

**Validate against the chaos lab.** `PROFILE_ARGS="--profile otics" ./lab.sh up` starts
two deliberately fragile Modbus/BACnet simulators that empirically exercise the safety
model above — see `docs/chaos-lab.md` and
`quantum-chaos-enterprise-lab/expected_results_otics.md`.

### 9.5 Firmware CVE Correlation (Phase 142)

QUIRK correlates each fingerprinted device's vendor, model, firmware version and OS family against a
small, curated, NVD-cited local CVE catalog (`quirk/scanner/hw_cve.py::CVE_TABLE`) — never a
live NVD API call, so correlation works fully offline and cannot be used to fingerprint the
scanning host to an external service. This is the fourth advisory-only hardware signal after
SNMP (§9.1), CNSA 2.0 tiers (§9.2), and Modbus/BACnet (§9.4).

**`quirk cve status` — catalog freshness.** Same table shape as `quirk qramm status` (source,
last verified, days remaining, status); `quirk compliance status` prints a different, per-framework table:

```bash
quirk cve status
quirk cve status --format json
```

The text form prints one row: the source (`NVD`), the snapshot's `last_verified` date, the
days remaining before the 30-day staleness threshold, and a FRESH/STALE status. Below that
it prints the catalog entries, one row per affected branch (vendor, model, CVE id, severity,
branch, affected-before release, source URL). An entry with one version range prints one row
with branch `-`. A Junos entry that lists several release lines prints one row per line, and
`no fix (all affected)` in the affected-before column means that line has no fixed release.
`vendor match` there means a vendor-and-model-only entry with no version bound. With
`--format json` it prints the source, `last_verified`, a `verdict` and the catalog entries
(vendor, model, CVE id, severity, `affected_before`, `affected_branches`, source URL).
`affected_branches` is a list of `{"branch", "fixed"}` objects. For an entry with several
branches, `affected_before` is `null`: read `affected_branches` instead. The table-level
`last_verified` is the oldest of the entries' own dates (see `docs/configuration.md`).
Exit code `0` when fresh,
`1` when stale — the same 0/1 convention used by `quirk qramm status` (§7) so CI and
pre-engagement scripts can gate on it. All four catalog status commands (`quirk qramm status`,
`quirk cve status`, `quirk compliance cmvp status` and `quirk compliance status`) honour
`QUIRK_CI_STALENESS_OVERRIDE_DATE`, which overrides "today" for staleness-gate testing. The
compliance map's own CI gate (`tests/test_compliance_freshness.py`) and the Compliance freshness
row of `quirk doctor` do not read it; they always use the real date. A malformed
override value is logged as a warning and ignored, falling back to the real system date
rather than crashing the command. For `quirk cve status` the text output, the `verdict` printed by
`--format json` and the exit code all follow the same override date. `quirk compliance status` always exits `0`; when a mapping is stale (under
the real date or the override) it prints a `WARNING:` line, above the table in text mode and on
stderr with `--format json`, so stdout stays valid JSON.

**The CVE advisory scanner signal.** During report/dashboard generation, QUIRK calls
`correlate_device(vendor, model, firmware, os_family)` for every device with a known
(non-"Unknown") vendor. The firmware version and OS family come from one rule
(`hw_cve.firmware_for_correlation` and `hw_cve.os_family_for_correlation`), first match wins:

1. The firmware string the Modbus or BACnet probe read (OT devices).
2. The stored `firmware_version` and `firmware_os_family` columns. Fingerprinting and the
   bulk SNMP sweep fill them from device text through QUIRK's own extractor, in precedence
   order SNMP `sysDescr`, then HTTP management page text, then the SSH banner. A reading from
   a higher-precedence source replaces one the same scan took from a lower one, family and
   version together (a device identified from its HTTP page and later answered by the bulk
   SNMP sweep takes the `sysDescr` reading); a lower or equal source only fills what is empty.
   A version is stored only when it comes from text naming that same family, and a Cisco
   version only from the family's own phrase (`Cisco IOS Software, …, Version X`), never from
   an unrelated `Version` elsewhere on a page. A ROM/bootstrap version (`12.2(44r)SE3`) is not
   taken as the firmware version.
3. For hardware rows written before these columns existed, the version and family read back
   from the stored SNMP `sysDescr` at report time.

Network-OS catalog entries (Cisco IOS, Juniper Junos) are keyed by vendor and OS family, and a
device reaches them through the family read from its own text, not through its model name. A
device with no OS family after these steps matches no network-OS entry; QUIRK never guesses the
family from the shape of a version string (an ASA or NX-OS version looks like an IOS one).
Versions are compared with a per-family grammar (IOS trains such as `15.2(4)M3`, IOS-XE,
Junos `R`/`S`/`X…-D` releases, FortiOS builds, PAN-OS `-hN` hotfixes). An IOS train is honoured
only when the catalog boundary names one; a boundary without a train compares numerically. A
version that cannot be parsed, or that sits on a different release line from the catalog
boundary, is not compared and never matches. Two confidence levels:

- **high confidence** — the device's parsed firmware version falls inside a CVE entry's
  documented affected range (an NVD "prior to X" boundary, exclusive `<`). For an entry that
  lists several release lines (for example CVE-2021-0283 on Junos), the device's own line is
  checked against that line's fixed release; the most specific line wins, and a line with no
  fixed release is affected throughout.
- **medium confidence** — only a vendor+model match exists (the curated entry has no
  version boundary); QUIRK does not guess whether the specific firmware is actually
  affected. An entry that does have a version boundary never matches a device whose
  firmware string is missing or cannot be parsed, and an entry with several release lines
  never falls back to a medium match when none of its lines matches.

**Where the version is read, per vendor and surface.** This is what the code reads; cells
marked "not read in practice" are surfaces where the extractor would accept a version but the
device does not normally show one without logging in.

| OS family | SNMP `sysDescr` | HTTP management page | SSH banner |
|-----------|-----------------|----------------------|------------|
| Cisco IOS | Version read (for example `Version 15.2(4)M3`) | Not read in practice | Partial: the banner (for example `SSH-2.0-Cisco-1.25`) gives the SSH implementation version, not the IOS release |
| Cisco IOS-XE | Version read; the family comes from `IOS-XE` / `IOSXE` text (including `CAT9K_IOSXE`) or an `X86_64_LINUX_IOSD` image name (ISR4K, ASR1K) | Not read in practice | Partial, same banner |
| Juniper Junos | Version read (for example `JUNOS 12.3R12-S19.1`) | Not read in practice | Partial: the banner carries no Junos release |
| Fortinet FortiOS | Not read: `sysDescr` is empty by default, and the FortiOS version OID is not queried | Read only when the page text carries the release (`v7.2.5,build1517`) | Partial: the banner carries no FortiOS release |
| Palo Alto PAN-OS | Not read: `sysDescr` (`Palo Alto Networks PA-xxxx series firewall`) names the family but carries no version, and the PAN-OS version OID is not queried | Not read in practice | Partial: the banner carries no PAN-OS release |

SSH reach is partial for all four vendors: an SSH banner almost never carries the OS release.
The catalog's network-OS entries cover Cisco IOS and Juniper Junos today. An IOS-XE, FortiOS
or PAN-OS version is stored when it is read, but no catalog entry is keyed by those families
yet, so it matches nothing. Querying the FortiOS and PAN-OS version OIDs is a tracked follow-up
(ledger row `261209-snmp-vendor-version-oids-fortios-panos`).

**Upgrading from a build before Phase 259.** Older hardware rows have no stored version, so the
report reads it back from the stored `sysDescr`, and the next scan stores the same reading. No
`cve_delta` event (§9.7) fires for an SNMP device just because of the upgrade. Devices whose
version is now read may show CVE matches that earlier reports did not show; that is the new
reach, not a catalog change.

**Firmware CVE matches are advisory-only — never a severity finding, and never a score or
remediation-tier input.** This is a hard architectural boundary (CVE-01/CVE-04): the CVE
correlation module imports nothing from `intelligence/scoring.py` or `hardware_tier.py` (it
imports only standard-library modules), and a dedicated regression test
(`tests/test_cve_score_guard.py`) enforces in CI that no score weight is CVE-derived and that
`assign_tier()` ignores CVE attributes. Operators
should treat CVE matches as "worth investigating," not as a scored risk the readiness score
already accounts for.

**BACnet vendor-name resolution (Phase 147, decision D-147-02-A).** BACnet's raw Who-Is/I-Am
probe returns only a numeric ASHRAE vendor ID and a raw model string — neither can match the
CVE catalog's `(vendor_name, product_family)` keys on its own. As of Phase 147,
`quirk/scanner/bacnet_vendors.py` — a curated-catalog + staleness-gate module mirroring
`hw_cve.py`'s own shape, on a **365-day cadence** (`quirk cve status`'s 30-day cadence does
not apply to this table; ASHRAE vendor-ID assignments are append-only/stable) — resolves the
numeric vendor ID and raw model to real vendor/product-family names *before* `correlate_device()`
is called. This is what makes the curated `("Johnson Controls", "Facility Explorer")` CVE
entry reachable for a real BACnet FX16 fingerprint. Coverage is intentionally curated, not
exhaustive: an unrecognized vendor ID displays the raw numeric value exactly as before this
phase, with no regression and no crash. See `docs/report-interpretation.md` §10.8 for the
consultant-facing rendering contract.

See `docs/report-interpretation.md` §10.7 for the report/dashboard rendering contract, and
`docs/configuration.md` for the 30-day staleness cadence and re-verification procedure.

---

### 9.6 Device Re-Identification Fields (Phase 154)

As of Phase 154, every fingerprinted `HardwareDevice` row carries three new per-device fields
that record device-identity evidence and honest probe outcomes. None of these
are rendered as report or dashboard columns yet (deferred to a later release) — they are
scanner-internal fields today, documented here so operators understand the underlying data
model and the retention/last-known-good behavior it drives.

- **`ssh_host_key_fingerprint`** — the SHA256 SSH host-key fingerprint QUIRK's existing
  `ssh-audit` run already captures for the device. Because a host key is tied to the device
  itself (not its current IP), this fingerprint is an identity signal that would survive a
  DHCP lease renewal or a re-IP, which a `host:port` match alone cannot. QUIRK records it but
  does not yet match devices on it: drift reconciliation, the last-known-good projection and
  history retention all key on `(host, port)`.

- **`match_confidence`** — `high` when a `ssh_host_key_fingerprint` was captured for the
  device, `low` when the device could only be matched on `host:port`. `low` covers three
  distinct cases operators should be aware of: HTTP-only devices, SNMP-only devices, and —
  importantly — **SSH-reachable devices scanned from a host that does not have `ssh-audit`
  installed**. Operators who want `high`-confidence coverage across their SSH-reachable
  hardware should install `ssh-audit` on the scanning host (see §6.2). A device found only by
  the standalone bulk SNMP sweep (a port-161 row built outside `fingerprint_one()`) gets no
  `match_confidence` value at all (NULL), not `low`.

- **`probe_status`** — `success` when the fingerprinting probe got any response at all,
  including an honest `vendor="Unknown"` result (an unrecognized device that still answered
  is a successful probe, not a failure). `failed` means the probe errored, timed out, or
  nothing on the device answered at all.

**`match_confidence` is not the same field as the pre-existing `confidence` column.**
`confidence` (used elsewhere in hardware fingerprinting, e.g. §9.2's tier-assignment cap) describes
confidence in a *probe result* — how sure QUIRK is about a parsed vendor/model/firmware value.
`match_confidence` describes confidence in *cross-scan device identity* — how sure QUIRK is
that two rows scanned at different times represent the same physical device. A device can have
high result confidence (a cleanly parsed vendor/model) and low match confidence (no SSH host
key to re-identify it by), or vice versa; the two fields are independent.

See `docs/report-interpretation.md` §10.9 for how `probe_status` drives which row is shown as
a device's current state, and `docs/configuration.md` for the retention window
(`hardware_history_retention_days`) that bounds how long old probe rows are kept.

**Tuning `hardware_drift_event_retention_days` (Phase 157, HWLC-16).** A separate retention
knob, `scan.hardware_drift_event_retention_days` (default `365`), bounds the age of rows in the
`hardware_drift_events` table described in §9.7 below — see `docs/configuration.md` for its
full mechanism.

- **Raise it** on long engagements where a client wants multi-year drift history for
  year-over-year lifecycle comparison — there is no hard ceiling.
- **Lower it** if disk pressure on a long-running console instance becomes a concern; a smaller
  window keeps the `hardware_drift_events` table smaller.
- **Lowering it deletes history irreversibly on the next scan.** The purge is a hard delete, not
  an archive — once a drift event ages past the configured window and a scan runs, that row is
  gone. Lower the value only when the older history is genuinely no longer needed.
- **No separate command or schedule.** The purge runs automatically during every full scan's
  hardware-persistence step (a `--check-in` re-probe does not run it) — there is no
  `quirk hardware purge` equivalent for drift events and no cron job to configure.

---

### 9.7 Hardware EOL/EOS Catalog + Lifecycle Drift Events (Phase 155)

As of Phase 155, QUIRK tracks two additional advisory-only hardware lifecycle signals on top
of the fingerprinting/tier/CVE foundation from §9.1–§9.6: a curated vendor end-of-life catalog,
and cross-scan drift events derived by reconciling a device's fingerprint history.

**Hardware EOL/EOS catalog.** `quirk/scanner/hardware_eol.py::EOL_TABLE` maps each
`(vendor, model)` pair to a curated end-of-life / end-of-support date pair, mirroring the
existing curated-catalog + staleness-gate pattern used by `hw_cve.py` (§9.5),
`bacnet_vendors.py` (§9.5), `quirk/compliance/__init__.py`, and `quirk/qramm/model_meta.py`.
Unlike CVE disclosures — which are continuously published and gated on a 30-day cadence — vendor
EOL/EOS announcements are infrequent, pre-scheduled events published via dedicated lifecycle
bulletins months or years in advance. The EOL catalog is therefore gated on a **365-day**
cadence (`STALENESS_THRESHOLD_DAYS = 365` in `hardware_eol.py`), the same cadence used for the
compliance mappings and the BACnet vendor catalog. CI enforces this via
`tests/test_eol_staleness.py`, which fails once the catalog's `last_verified` date is more than
365 days old.

When CI (or a local `pytest` run) reports the EOL catalog stale, follow the same 3-step
re-verification procedure the other date-gated catalogs use (never bump the date without
actually re-verifying it against the sources):

1. Re-verify each `EOL_TABLE` entry against its `source_url` — confirm the published EOL/EOS
   dates have not changed and are still cited to a live vendor or aggregator page.
2. Bump `EOL_TABLE_META["last_verified"]` in `quirk/scanner/hardware_eol.py` to today's ISO date.
3. Commit with `chore: re-verify hardware_eol catalog (YYYY-MM-DD)`.

**What EOL data changes about a scan.** As of Phase 155, `HardwareDevice.eol_date` is populated
from this catalog automatically during fingerprinting via `apply_eol_date()`. Most fingerprint
paths (SSH banner, HTTP management, SNMP, Modbus, BACnet) converge on a single call site inside
`fingerprint_one()`; the standalone SNMP-only bulk-discovery sweep in `run_scan.py` builds its own
`HardwareDevice` rows outside that waterfall and calls `apply_eol_date()` separately at its own
construction site, so rows from both paths get `eol_date` from the catalog, not just the ones
routed through `fingerprint_one()`. (If a fingerprint raises before that terminal step, the
`failed` row it returns has no `eol_date`.) This interacts with the pre-existing (Phase
128) CNSA 2.0 tier-assignment rule in `hardware_tier.py::assign_tier()`: a device whose EOL date
falls before 2030-01-01 is assigned **Tier N/A**, regardless of its PQC support status. Because
the EOL catalog was dormant before this phase, populating a real EOL date can legitimately move
a previously Tier 1/2/3 device to Tier N/A on its very next scan. **This is intended behavior,
not a regression** — a device whose vendor has already end-of-lifed it is not a candidate for
PQC remediation planning in the same sense as a supported device, so Tier N/A takes it out of
the PQC tiers: the dashboard and the reports label it "EOL before PQC migration window" (an INFO
advisory on the dashboard) instead of giving it a PQC deadline. Operators who see a device's tier shift to Tier N/A after
upgrading to a build that includes this catalog should expect it, not file a bug.

**Lifecycle drift events.** Every hardware-device commit during a scan now triggers
`reconcile_device_history()` (`quirk/scanner/hardware_drift.py`), which compares a device's most
recent successful probe rows against its scan history and — when a change is corroborated —
persists a row to the `hardware_drift_events` table. Four event types are tracked
(`EVENT_TYPES` in `hardware_drift.py`):

- **`tier_crossing`** — the device's stored CNSA 2.0 remediation tier changed between scans
  (for example Tier 2 → Tier 1, or a shift to/from Tier N/A driven by the EOL catalog above).
- **`upstream_mitigated_change`** — the device's SNMP-confirmed crypto-bridge evidence state
  changed (see §9.3's `partial_only` → `upstream_mitigated` promotion).
- **`cve_delta`** — the set of correlated firmware CVEs (§9.5) changed between scans, e.g. a
  catalog update surfaced a newly-applicable CVE for the device's fingerprinted firmware.
- **`eol_state_change`** — the device's EOL classification (`"approaching"` — within 12 months
  of its EOL date — or `"passed"` — already past it) changed between scans.

**Confirmation window.** Tier, bridge-evidence, and EOL-state changes are gated by a **2-of-3
confirmation window**: a new value must be corroborated by at least 2 of the device's last 3
successful probes before it is recorded as a drift event. A single dropped packet or transient
network hiccup that produces one anomalous reading therefore does **not** generate a false drift
event — only a value that holds across the majority of the recent window does. (CVE-delta events
are the one exception: they are computed as a direct two-row diff, not N-of-M gated, since a CVE
catalog update should surface immediately rather than wait for confirmation.)

**Devices found only by the SNMP sweep (Phase 259).** The bulk SNMP sweep builds its own
hardware rows for hosts that no SSH endpoint covers. Before Phase 259 those rows kept
`pqc_status` `unknown`. They now get the same catalog PQC status and confidence that
fingerprinting gives the same `sysDescr`, through one shared rule
(`hardware_scanner.apply_matrix_pqc_status`). The sweep sets only those two fields, only when
the row's status is still unknown, and only from an entry for the row's own vendor; it never
replaces a vendor or model a banner or HTTP probe already set. Expect one round of drift churn
after upgrading: a sweep-only device whose tier changes because of this (for example a Palo Alto
firewall moving from `unknown` / Tier 2 to `unsupported` / Tier 1) records one `tier_crossing`
event, on the second scan after the upgrade (the 2-of-3 window above), and none after that. A
device whose tier does not change (a sweep-only Cisco IOS row goes from `unknown` to `partial`
and stays Tier 2) records none. This churn reflects the new rating, not a change on the device.

Drift events accumulate in the `hardware_drift_events` table and are **deduplicated per
`(host, port, event_type)`** — a stable value that holds across many consecutive scans is
recorded once, not once per scan. Like every other signal in this section, drift events are
**advisory-only**: `hardware_drift.py` is never imported by `quirk/intelligence/scoring.py`, and
a dedicated regression test (`tests/test_cve_score_guard.py`) enforces that boundary in CI. A
scan's readiness score is identical whether or not drift events were recorded during it.

Dashboard and report surfacing of `hardware_drift_events` rows shipped in Phase 156 — see §9.8
below and `docs/report-interpretation.md` §10.10.

### 9.8 Recent Lifecycle Changes Dashboard Section (Phase 156)

As of Phase 156, the `/hardware` and `/compare` dashboard pages render a "Recent Lifecycle
Changes" section surfacing the `hardware_drift_events` rows persisted by §9.7's reconciliation
engine. It is a structurally and visually distinct advisory card — separate teal-accented chrome,
never reusing the tier/PQC/confidence/SNMP badge palette — so it reads as clearly different from
the scored-finding chrome elsewhere on the page.

**What appears.** Each row shows: an event-type icon and label, the device's identity
(`host:port` plus vendor/model), the literal `{old_value} → {new_value}` transition, a direction
indicator, and the detection date. The most recent events render inline; older ones are tucked
behind a collapsible "Show older lifecycle changes (N)" disclosure so the section doesn't dominate the page on
a long-running device.

**The four event types** are the same ones recorded by §9.7's reconciliation engine, with these
display labels: Tier crossing, Bridge mitigation change, CVE correlation change, EOL/EOS state
change.

**Direction vocabulary.** Each event carries one of three direction labels — **Improved**,
**Worsened**, or **Changed** — derived from the CNSA 2.0 tier ordering (§9.2), not from a
severity ranking. "Changed" (backed by the internal `neutral` value) covers event types with no
inherent better/worse direction, such as a CVE-delta or an EOL-state change — those are simply
different, not improved or worsened.

**Two empty states, and how to tell them apart.** The section distinguishes "no prior scan
exists yet" (a device's very first scan, by construction, has no lifecycle history to show) from
"a prior scan exists but nothing changed" (the device has been re-scanned and its lifecycle
state has been stable). Both render as advisory copy in the same card location, with different
wording — never a blank space that could read as a missing feature.

**Where it appears.** On `/hardware`, the section renders as a sibling block after the device
table, visible even when the device table itself shows its own empty state. On `/compare`, the
same section renders sourced from the compared scan pair's drift events, after the existing
comparison tabs.

**Advisory-only, no score contribution.** Like every other signal in this section, drift events
shown here carry no severity and make no contribution to the quantum-readiness score — see
`docs/report-interpretation.md` §10.10 for the verbatim advisory caption and how it renders
across the HTML, PDF, and DOCX report formats.

### 9.9 Check-in Scan Mode (`--check-in`, Phase 159)

As of Phase 159 (HWLC-13), `--check-in` is a lightweight, opt-in re-probe of the hardware fleet
QU.I.R.K. already knows about. It exists for the common between-engagements case: a consultant
wants to see whether anything on a previously fingerprinted fleet has drifted, without paying the
cost of a full scan.

```bash
python run_scan.py --config config.yaml --check-in
```

**`--check-in` is a bare boolean opt-in on `run_scan.py`, not a `--profile` value.** If you pass
`--profile` with it, the profile has no effect — `--check-in` is a separate short-circuit that
fires immediately after database initialization, and none of the timeout, concurrency or
connector defaults a profile sets are read by the check-in re-probe.

**What it does and does not do:**

- **Targets** are the latest successful `HardwareDevice` row per `(host, port)` — the same
  last-known-good projection described in §9.6 — never a fresh network sweep.
- **No discovery.** Network/CIDR discovery, nmap liveness pre-passing, and target expansion are
  all skipped entirely.
- **No non-hardware scanner phases.** TLS, SSH, JWT/API, container, source-code, and cloud KMS
  scanning are all skipped. Only the hardware-fingerprinting probe family is re-run.
- **The device's stored `fingerprint_method` decides where re-probing starts.** An `ssh_banner`
  device gets a fresh SSH banner grab followed by the normal fingerprint waterfall, so the
  HTTP-management and SNMP probes still fire when the new banner no longer identifies the
  vendor; an `snmp` device skips the HTTP-management probe, and is skipped altogether when
  `connectors.enable_snmp` is off; a `modbus` or `bacnet` device gets
  only the OT/ICS probes; an `http_mgmt` device, or one with no recorded method, gets the full
  waterfall. With `connectors.enable_bacnet` on, the BACnet probe also runs against every
  re-probed device, as it does in a normal scan.
- **`modbus`/`bacnet` devices are skipped** when `connectors.enable_modbus` /
  `connectors.enable_bacnet` are off, exactly as they are during a normal scan — a check-in never
  force-enables OT/ICS probing.
- **Check-in rows get a computed tier.** Each re-probed row goes through the EOL-date and
  tier derivation (§9.2) before it is stored, so a check-in no longer writes `Tier N/A` over a
  device a full scan had tiered.
- **An empty fleet is a clean no-op.** If no `HardwareDevice` rows exist yet (no prior scan has
  ever fingerprinted a device), `--check-in` prints an operator message and exits `0` with **zero
  hardware or drift rows written** — it never errors out (the database file itself is still
  created and migrated first, because the short-circuit runs after database initialization).
- **Persists only hardware rows** — `HardwareDevice`, `hardware_drift_events` and
  `vendor_pqc_trend_events` — through the same `persist_and_reconcile()` chokepoint (§9.7)
  used by a full scan, which also applies the history-retention purge and the lifecycle
  notifications of §9.12 (when those are configured, each delivery attempt also adds an
  `integration_deliveries` audit row). Every `HardwareDevice` and drift row it writes carries
  **`is_partial_scan=True`**.
- **Never produces a readiness score or a full report.** A check-in run does not invoke the
  scoring engine, the HTML/PDF/DOCX report writer, or the CLI/markdown executive summary. Run a
  full scan (no `--check-in`) to get an updated readiness score.

**Example CLI summary** (printed to the log, advisory-only, no return value):

```
[Check-in re-probe - partial scan, not scored]
  Scope: fleet-wide - re-probes every known device from all scans, not one scan's devices.
  Devices re-probed: 4 | Success: 3 | Failed: 1 | Drift events: 2
  Not scored - run a full scan for an updated readiness score.
```

**Where check-in-sourced data shows up afterward.** Devices and drift events written by a
check-in carry `is_partial_scan=True`. A check-in re-probes the whole fleet, so its rows belong to
no scan's report (Phase 262): they are not carried into the HTML, DOCX, PDF or CLI reports, `/print`,
Export PDF or the CBOMs. They show on the fleet-wide views — the `/hardware` and `/compare`
dashboard pages, `GET /api/hardware/drift`, and `CompareResponse.hardware_drift` — marked rather
than filtered out: drift events show a "Partial re-probe" badge on the dashboard, and device rows
on `/hardware` show a "Check-in" badge and "Check-in" in the "Last seen in scan" column (see
`docs/report-interpretation.md`'s check-in section for the exact reader-facing wording). A
check-in never writes a scan record (no `crypto_endpoints` rows), so it does not appear in the
scan lists that feed `/api/scans` or `/api/trends`.

**Putting a check-in on a schedule (Phase 162, HWLC-20).** Rather than remembering to run
`--check-in` by hand, register it with the scheduler:

```bash
quirk schedule add --name nightly-checkin --cron "0 2 * * *" --check-in
quirk scheduler run      # the long-running dispatch loop
```

- **No `--target` is needed or accepted as meaningful.** A check-in re-probes the fleet already
  recorded in the database (`latest_successful_hardware_devices()`), so there is nothing to aim
  it at. With `--target` omitted, the stored target reads `(known fleet)` in
  `quirk schedule list` and on the dashboard; a `--target` you do pass is stored but ignored.
- **No `--profile` applies.** The dispatcher emits `run_scan --check-in` and deliberately no
  `--profile`, because check-in mode short-circuits before any profile is read. A dispatched
  command that named a profile would misrepresent what actually runs.
- **A scheduled check-in is the same code path as a manual one.** There is no second
  implementation, so every HWLC-13 guarantee above holds identically: `is_partial_scan=True`,
  the partial-scan banner, no readiness score, and exclusion from `/trends` and `/compare` as a
  scored session.
- **The dashboard marks them.** `/schedules` shows a `check-in` chip beside the schedule name so
  a lightweight re-probe is distinguishable at a glance from a scored profile scan.

Enable, disable and remove them exactly like any other schedule
(`quirk schedule enable|disable|remove <name>`).

### 9.10 Catalog-Level PQC Vendor Trend Tracking (Phase 160, HWLC-17)

As of Phase 160, QUIRK tracks **vendor-scoped** PQC-status change over time, in addition to
the existing per-device drift tracked in `hardware_drift_events` (§9.7).

**What a vendor PQC trend event is.** A confirmed, fleet-wide change in a vendor's
catalog-assigned `pqc_status` (e.g. `unsupported` → `partial`), recorded as a discrete row in
the `vendor_pqc_trend_events` table. Each row carries the vendor, the event type
(`pqc_status_change`), the old and new `pqc_status` values, and the timestamps the change was
detected and confirmed.

**How it differs from per-device drift.** `hardware_drift_events` (§9.7) is per-`(host, port)`
— it tells you a specific device changed. `vendor_pqc_trend_events` is vendor-scoped, has no
`host`/`port` column at all (cross-device, cross-host). The two tables are structurally distinct
and serve different questions: "did this device change?" vs. "did this vendor's catalog posture
change?"

**Confirmation gate.** Like the tier, bridge-evidence and EOL-state drift events of §9.7 (CVE-delta
events are not gated), a vendor trend event only fires after N-of-M confirmation (N=2 of M=3,
the same `DEFAULT_N`/`DEFAULT_M` the drift events use) —
but the window here samples the **3 most-recently-scanned distinct devices of that vendor**, not
repeated scans of one device and not the vendor's entire fleet. This means a single noisy or
repeatedly-rescanned host cannot, by itself, trigger a vendor-level event, but it also means the
signal reflects a recent sample rather than an exhaustive fleet-wide census — a vendor with many
active devices is judged on its 3 most-recently-seen ones. It also means a vendor's first-ever
observed device never produces an event — there is nothing to compare it against yet.

**One-time vendor trend event after upgrading to Phase 259.** Before Phase 259, a device found
only by the SNMP sweep kept `pqc_status` `unknown` while a fingerprinted device of the same
vendor got the catalog status, so a vendor's recent sample could hold both. That disagreement
could already fire a `pqc_status_change` event (for example `unknown` → `partial` for Cisco, or
`unknown` → `unsupported` for Palo Alto) when an older `unknown` sweep row sat in the sample next
to newer rated rows. Phase 259 rates sweep rows with the same rule (§9.7), so the fleet
converges: expect at most one such event per vendor after the upgrade, while stale `unknown`
rows are still in the sample, and none after that. A staggered rescan of the hardware lab gave
exactly one `unknown` → `partial` event for Cisco, and the same event fired on a pre-259 build.

**Querying it.** `GET /api/hardware/vendor-trends` returns the bounded, newest-first list:

```bash
curl -H "Authorization: Bearer $QUIRK_API_TOKEN" \
  "http://127.0.0.1:8512/api/hardware/vendor-trends?limit=50"
```

- Authenticated with the same dashboard bearer token as the other authenticated dashboard API
  routes (§2.4; `/api/health` and `/api/config` are open, and the sensor push route takes a sensor
  token instead) — no separate credential.
- `limit` accepts 1–200 (default 50); a `truncated: true` flag in the response body indicates
  more rows exist than were returned.
- Each event exposes `vendor`, `event_type`, `old_value`, `new_value`, `detected_at`, and
  `confirmed_at` — no host/port, no score, no numeric field.

**Advisory-only, no score contribution.** Like `hardware_drift_events`, vendor PQC trend
events never affect the readiness score — `quirk/intelligence/scoring.py` imports neither
`quirk/scanner/hardware_drift.py` nor `quirk/models_util.py`, and `tests/test_cve_score_guard.py`
enforces in CI that the scoring module never references `hardware_drift` and that no
vendor-trend module imports the scoring engine or references its weights.

**Now rendered in the reports.** As of Phase 161 (HWLC-19) vendor PQC trend events are
rendered in the HTML (and the PDF made from it), DOCX and CLI technical reports and on the dashboard `/hardware` page — see
§9.11 below. The endpoint above remains available for direct queries.

---

### 9.11 Vendor PQC Status Trends on the Dashboard (Phase 161, HWLC-19)

The `/hardware` page carries a **Vendor PQC Status Trends** section immediately below Recent
Lifecycle Changes (§9.8). It renders the same `vendor_pqc_trend_events` rows the §9.10 endpoint
serves.

- **Advisory-only.** The section uses the non-severity advisory chrome — no red/amber/green
  severity colouring and no alert chips — because vendor trends never affect the readiness score.
  The caption "Advisory — vendor PQC status trends do not affect the readiness score." is always
  visible, never collapsed behind a disclosure.
- **Vendor-scoped.** Rows describe a vendor's fleet-wide posture, not a device, so there is no
  host, port or severity column. See `docs/report-interpretation.md` §10.13 for the column
  meanings and how to explain them to a client.
- **Independent of drift.** The section renders whether or not this scan produced device drift
  events, and shows a plain empty-state card — not a blank area or a spinner — when there are no
  trend events to show.
- **Truncation.** The API returns up to 50 events by default. When more exist, the section renders
  a plain-text note rather than pagination controls.

---

### 9.12 Hardware Lifecycle Notifications (Phase 161, HWLC-14)

QUIRK can notify you when a scan detects that a device's lifecycle posture got *worse*. Enable it
with the `notify_on_hardware_lifecycle` key in the `notifications:` block of the YAML file that
`QUIRK_CONFIG_PATH` names in the scanning process's environment — the scan's own config file
is used when it has a `notifications:` block, otherwise `QUIRK_CONFIG_PATH` is consulted, so with
neither present nothing is sent and nothing is audited. (The scheduler reads `QUIRK_CONFIG_PATH` only.) See
`docs/configuration.md`. It is **off by default**.

**What triggers a notification**

Exactly two things:

| Trigger | Notifies? |
|---|---|
| A **worsening** remediation-tier crossing (e.g. Tier 1 → Tier 2) | Yes |
| Any **EOL/EOS state change** | Yes |
| An **improving** tier crossing (e.g. Tier 2 → Tier 1) | **No — deliberately** |
| A CVE correlation change or bridge-mitigation change | No |
| A vendor PQC trend event (§9.11) | No — catalog-level, not device-level |

Improving crossings are deliberately silent. The feature exists to surface degradation that needs
action; paging an operator because a device got *better* trains them to ignore the channel.

**Where it delivers**

Email and webhook only — Slack is not a destination for lifecycle alerts. Delivery reuses the
existing `email:` and `webhook:` configuration and credential model; enabling the key without
either configured changes nothing.

**Audit trail**

Every delivery attempt — success or failure — is recorded in the `integration_deliveries` table
(one row per configured channel). Qualifying events from one hardware-persistence batch are sent
as one summary (a scan run with SNMP enabled persists, and notifies, the SNMP batch as a second batch: new
answering devices, and updates to devices fingerprinted earlier in the same scan), and the `scan_id` column carries a composite identifier of the form
`{host}:{port}:{event_type}:{event_id}` naming the first qualifying drift event of that
summary, so an alert can be traced back to the drift event that produced it.

**Failure isolation**

Notification delivery is advisory-only and can never abort a scan. The dispatch hook sits inside
`persist_and_reconcile()` and is wrapped so that a failing SMTP server, an unreachable webhook, a
misconfigured credential, or an entirely uninstalled notification extra is logged (and a failed
send is also audited) but
leaves the scan, the sensor push, or the air-gap import completely unaffected. A notifications file that
exists but cannot be read (a YAML syntax error, a binary file) logs one WARNING that names the file and the
error class, and notifications are skipped for that run. A Slack delivery skipped because `slack_sdk` is not
installed or the webhook env var is unset is recorded as `skipped` with its reason, not as `ok`; an unset
webhook env var on the webhook channel stays `failed`. Each channel refuses loopback and private addresses
unless its block in `config.yaml` sets `allow_internal: true`; cloud-metadata and link-local addresses are refused
when the destination is checked before sending,
and the option is `config.yaml`-only. Settings › Notifications shows "Internal hosts: allowed by config.yaml"
on a channel that opts in, with a notice that saving on the page replaces that block and that channels saved
there cannot reach internal hosts. If you enable
notifications and see nothing arrive, check the `integration_deliveries` rows first — the attempt
will be recorded there with its error summary even when delivery failed. No rows at all after a
qualifying change means neither the scan's own config nor `QUIRK_CONFIG_PATH` names a config that
enables the key, that config has neither an `email:` nor a `webhook:` block, or the file failed to parse (a malformed
YAML file disables notifications for that run, with one WARNING on stderr naming the file and the error class).

---

## 10. Discovery Liveness Pre-Pass

As of Phase 145 (DISC-03), every nmap-discovery batch (a scan run with `--discovery nmap`) runs a cheap TCP-based liveness
pre-pass before its full port sweep. This shrinks scan time on large, sparse ranges by
skipping the expensive `-sT` sweep against hosts that never answer. A run that reuses cached
discovery results (`--cache --resume`) runs no pre-pass at all (see §10.5).

### 10.1 What it does

Before `run_nmap_discovery()` sweeps a batch, QUIRK runs `run_nmap_liveness_check()`
against that same batch: an `nmap -sn -PS<ports>` probe (host discovery only — `-sn` —
using a TCP SYN ping on the given ports, `-PS`, with `-n` to skip DNS resolution). Hosts
that respond are swept normally; hosts that do not respond are excluded from the sweep
and recorded as `liveness_skip` rows (see §10.5 and `docs/report-interpretation.md`).

This is **TCP-based, not ICMP-based** — `-PS` sends a TCP packet with the SYN flag to
the probed ports rather than an ICMP echo request. That matters because segmented
enterprise networks routinely filter ICMP but still route TCP, so a TCP-based liveness
probe correctly detects hosts that an ICMP `ping`-style check would wrongly report as
dead.

### 10.2 Which ports it probes (D-03)

The pre-pass reuses the same port list the sweep itself will use — a host that is
"live" only means it answered on at least one of those ports, which is exactly what the
sweep needs. For the `top1000` and `all` port scopes (see §3), `-PS` has no
`--top-ports` equivalent, so the pre-pass falls back to the full `-PS-` (1–65535) range
instead. A superset can never wrongly mark a host non-responsive, so this fallback is a
safe, reliability-first default (D-03) rather than a narrower approximation.

### 10.3 Privilege fallback

nmap's SYN-ping probe (`-PS`) normally requires raw-socket privileges. When those
privileges are not available, nmap automatically substitutes a TCP `connect` call for the
SYN probe. QUIRK does not try to detect the substitution from the probe's results; it
decides from the scanning process's own privileges instead.

QUIRK checks `os.geteuid()` exactly once per scan (via `_is_privileged()` in
`run_scan.py`) and, whenever the process is **not** confirmed to be running as root —
including on platforms that provide no way to check at all, such as the Windows sensor
build, where `os.geteuid` does not exist — it treats that as "not privileged" and
discloses the possible downgrade two ways:

- A logger message: *"liveness pre-pass may have silently degraded from a SYN probe to
  a TCP connect probe (no raw-socket privileges detected) — results remain valid but the
  pre-pass will run slower than intended."*
- A single persisted `privilege_fallback` advisory row in the scan artifact (one per
  scan, not one per batch — see §10.5). The executive markdown, HTML and DOCX reports
  show it as the line "Liveness pre-pass ran as a TCP connect sweep: no raw-socket
  privilege" beside the "Hosts undetermined" count.

**Results remain valid either way** — a TCP connect probe still correctly determines
host liveness, it is just slower than a raw SYN probe. Running the scan as root (or via
`sudo`) removes the advisory entirely, because `_is_privileged()` then returns `True`
and the fallback-disclosure call never fires.

### 10.4 What happens on failure

If the pre-pass itself fails (nmap errors or times out) for a batch, QUIRK
does not lose that batch's hosts: it logs the failure and sweeps the entire batch
unfiltered, exactly as if no pre-pass had run. (When nmap is not installed at all, the batch
loop never starts: the scan falls back to builtin discovery, or fails for the `top1000`/`all`
port scopes.) A batch where every host is
non-responsive short-circuits entirely — the sweep subprocess is never spawned for a
fully-dead batch.

### 10.5 Where to look afterward

Every liveness-skipped host produces its own `CryptoEndpoint` row in the scan artifact
with `scan_error_category="liveness_skip"` and the real host address, so a skipped host
is never silently dropped from that scan's record. The exception is a rerun that reuses cached
discovery results (`--cache --resume`): it replays only the cached targets, runs no pre-pass,
and records no `liveness_skip` or `privilege_fallback` rows, so hosts the original run skipped
are absent from the rerun's record. Neither kind of row is a finding or a scan error, so
neither lowers the readiness score: `liveness_skip` rows are disclosed in the "Hosts
undetermined" count and its breakdown, and a `privilege_fallback` row as the line above. See
`docs/report-interpretation.md` §12 and §13 for how to interpret them in a delivered report.

> **Operator note:** the total number of undetermined (skipped) hosts is now surfaced
> as an aggregate "Hosts undetermined" count in the HTML (and PDF) and DOCX reports, the
> executive summary and the CLI summary table (not the technical summary or the dashboard) — see
> `docs/report-interpretation.md` §13.

## 11. Chunked Discovery Progress and Per-Batch Scaling

As of Phase 146 (DISC-04/DISC-05/DISC-06), the chunked nmap discovery batch loop
introduced in Phase 144 reports its own progress in real time and scales each batch's
nmap subprocess timeout and timing aggressiveness to that batch's own size.

### 11.1 Where batch progress appears (DISC-04)

- **Dashboard:** the scan-job page renders a muted sub-line beneath the stage progress
  bar — "Batch N of M — X hosts checked" — while the current stage is `discovery`. It
  appears only after the first batch completes and disappears once discovery finishes.
  This is driven entirely by the existing job-status poll; no separate endpoint or
  websocket is used.
- **CLI:** on `--discovery nmap` runs, a line prints to stdout once per completed batch:

  ```
  Discovery: batch N/M (X hosts checked)
  ```

  This line is suppressed when `--quiet` is set. Both the dashboard fields and the CLI
  line are written from the exact same batch-loop bookkeeping in `run_scan.py`, so the
  numbers agree. One exception: on a resumed scan, a batch skipped as already complete
  prints `Discovery: batch N/M — skipped (completed on a prior run)` and does not update
  the dashboard line until the next batch that actually runs.

### 11.2 Per-batch timeout scaling (DISC-05)

Each nmap subprocess call inside the batch loop (both the Phase 145 liveness pre-pass
and the full discovery sweep) now receives a timeout computed per batch instead of a
single fixed value for the whole scan:

```
timeout_seconds = min(300, 30 + 0.26 * batch_size)
```

- **Base:** 30 seconds.
- **Per-host scaling:** 0.26 seconds added per host in the batch.
- **Ceiling:** clamped to 300 seconds per nmap call — the value the dashboard passed on every
  call before Phase 146 (the CLI's old `--nmap-timeout` default was 1800 seconds). A small batch (e.g. one host) finishes
  its timeout budget in well under a second over the base; a full 1024-host batch stays
  at or below the 300s ceiling.

### 11.3 Per-batch timing template (DISC-05/DISC-06/DISC-07)

Alongside the timeout, each batch also selects an nmap `-T` timing template for its port
sweep (the liveness pre-pass does not get one) based on its own size: `-T4` (aggressive)
for batches at or below 256 hosts, `-T3` (normal, nmap's default) for batches larger than
that. In practice `-T4` only changes nmap's RTT timeouts and caps its TCP scan delay at
10 ms — `_default_nmap_args` already hardcodes `--max-retries 1`, `--host-timeout 10s`,
and `--max-parallelism 100`, and per the nmap documentation explicit fine-grained options
take precedence over the template's defaults for those values.

### 11.4 `--nmap-timeout` no longer governs chunked discovery

The CLI's `--nmap-timeout` flag is deprecated and has no effect: nmap discovery always runs
through the chunked batch loop, whose per-batch formula in §11.2 replaces it, and no code
path reads the flag any more (its `--help` text says so). The dashboard's spawned
`run_scan.py` subprocess also no longer passes a static `--nmap-timeout 300` argument; the
300s ceiling is enforced entirely by the formula's own clamp.

### 11.5 CLI and dashboard share one discovery implementation (DISC-06)

The dashboard does not run its own separate discovery logic — it spawns the same
`run_scan.py` CLI entry point as a subprocess, so both surfaces execute exactly one
discovery code path. This is locked by a static/AST-based regression test
(`tests/test_cli_dashboard_discovery_parity.py`) asserting a single call site each for
`run_nmap_discovery()` and `run_nmap_liveness_check()`, both lexically inside the Phase
144 batch loop, and confirming `jobs.py` never calls `run_nmap_discovery(` directly.

## 12. OT/ICS Recurring-Scan Safety

Phase 141 (§9.4) introduced Modbus/BACnet fingerprinting with a deliberately narrow safety
model — read-only requests only (one Modbus Read Device Identification request; one BACnet
Who-Is plus two ReadProperty requests), a one-strike circuit breaker, and off-by-default
flags. That safety model was designed and validated for a **one-off, operator-initiated scan**.
Phase 156 closes a gap that model didn't cover: what happens when those same flags are wired
into a *recurring*, unattended scheduled scan.

**Why the gate exists.** The Modbus and BACnet scanners were designed for one read-only
probe per host in a single engagement, run by a human who has obtained authorization and is watching the
outcome. Unbounded, unattended recurring probing against fragile production control systems —
PLCs, RTUs, building-automation controllers — is a real outage risk, not a theoretical one; this
is the same risk class documented in §9.4's risk warning, now compounded by removing the human
from the loop entirely.

**The two conditions a scheduled run must satisfy.** A `quirk scheduler run` dispatch will only
allow Modbus/BACnet probing to reach a device if **both** of these hold:

1. `connectors.enable_recurring_otics: true` is set in the scan config the scheduler dispatches
   with.
2. The schedule's own cron expression's minimum firing gap is at or above the 168-hour
   (7-day) floor — see `docs/configuration.md`'s [OT/ICS Recurring-Scan Cadence
   Floor](configuration.md#otics-recurring-scan-cadence-floor-phase-156) section for
   exactly how that gap is derived.

If either condition fails, `enable_modbus`/`enable_bacnet` are stripped from that run's
generated config, with a WARNING on the scheduler's stderr, and the rest of the scheduled scan proceeds
normally — the run is never failed because of this.

**What an operator sees when creating a sub-floor schedule.** Creating the schedule always
succeeds — it is never rejected for this reason:

- Via `POST /api/schedules`: the response is `201`, with the new schedule's `advisories` array
  containing a message describing the sub-floor cron and the 168-hour floor it falls under.
- Via `quirk schedule add`: the schedule row is created as usual, and a yellow advisory line is
  printed directly beneath the normal "added" confirmation. Exit code stays `0`.

Neither surface returns a `422`/`400` for a sub-floor cron. This is intentional (see
`docs/configuration.md` for why): the scheduler applies one shared scan config to every schedule
it dispatches, so at creation time it cannot know whether OT/ICS will ever actually be enabled
for that schedule.

**Where to look when PLCs stop being fingerprinted.** If Modbus/BACnet devices that used to
appear in scheduled-scan results stop showing up, open that run's generated config,
`scan-config.generated.yaml`, in `<output directory>/scheduled/<schedule name>/<timestamp>/`. A
suppressed run has no `enable_modbus`/`enable_bacnet` keys under `connectors` there. Each
suppressed dispatch also logs a line of this shape at WARNING level (logger `quirk.cli.scheduler_cmd`):

```
OT/ICS probing suppressed for schedule 'nightly-plant-scan' (cron='0 * * * *'): removed keys ['enable_modbus', 'enable_bacnet'] — reason: cadence floor
```

It names the schedule, the exact keys stripped from the generated config, and the reason
(`cadence floor`, or `opt-in not enabled` when the recurring opt-in is off). `quirk scheduler run`
configures no log handler, but Python writes WARNING lines to stderr without one, so check the scheduler
output first; the generated config, `scan-config.generated.yaml`, is the second place to look and the
record you can always check.

## 13. Discovery Batch Resume

As of Phase 163 (DISC-08), a discovery scan interrupted mid-run and resumed via
`--resume-scan-id` skips the individual nmap-discovery batches that already completed
before the interruption, instead of re-probing every batch from zero.

### 13.1 What changed

Before this phase, resume was stage-granular only: `--resume-scan-id` skipped an
entire completed *stage* (e.g. `discovery`), but if `discovery` itself was interrupted
partway through, the next run re-probed **every** batch in that stage from scratch. At
`_MAX_HOSTS_PER_CIDR = 1024`, a /16 interrupted at batch 60 of 64 previously re-probed
all ~65,000 hosts on resume. It now re-probes only the ~4,000 hosts in the unfinished
batches (batches 61-64).

### 13.2 How to use it

1. Find the interrupted scan's ID with `--list-resumable`:

   ```bash
   python run_scan.py --config config.yaml --db-path output/quirk.db --list-resumable
   ```

   This prints every scan that has checkpoint rows but never reached a completed
   `reports` stage, newest first, with the stage and status of its most recent checkpoint
   and its age. Rows older
   than 72h are highlighted, but a run stays resumable until its batch cache files
   expire at 720h (see 13.4).

   The **Target** column reflects how the scan was started. For dashboard-dispatched
   `--job-id` runs, it shows the literal target string recorded at dispatch time
   (e.g. `10.0.0.0/24`). For `--targets-file` and other CLI runs — which have no such
   record — it shows a summary derived from the endpoints scanned so far for that run,
   e.g. `10.0.0.1, 10.0.0.2 (+3 more)`, truncated to the first 2 hosts. A run with no
   scanned endpoints yet (interrupted before any stage produced rows) shows
   `(no target recorded)` rather than a blank column.

   As of 5.29, CLI and scheduled scans write checkpoints too, so an interrupted CLI or scheduled run is listed here
   as well, and a scan recorded before 5.29 has no checkpoints and is never listed.

2. Re-run the identical command with `--resume-scan-id <scan_run_id>` added.

Note that an interrupted scan does **not** print its own `scan_run_id` to the console
— `--list-resumable` is the supported way to recover it. The ID is echoed only on the
resumed run, in the `Resuming scan <id>: N stages complete` line. A batch that is skipped on resume
prints `Discovery: batch N/M — skipped (completed on a prior run)` instead of the usual progress line.

`--cache` is not required for batch resume — batch resume does NOT require `--cache`.
Per-batch resume state is written on every run that has a `--db-path` set,
independently of the whole-discovery-stage `--cache` / `--cache-ttl-hours` cache. You
can omit `--cache` entirely and batch-level resume still works.

### 13.3 Where the state lives

Each completed batch produces two artifacts:

- A `ScanCheckpoint` row with a synthetic stage name `discovery:batch-N` (no new table,
  no schema change — the existing checkpoint mechanism is reused with a structured
  stage string).
- A JSON payload at `{output_dir}/.cache/discovery-batch-{scan_run_id}-{N}.json`
  holding two things: that batch's discovered open-ports list (`ports`), and the
  per-host "undetermined" advisory records produced by its liveness pre-pass
  (`liveness`). Both are restored when the batch is skipped — see 13.4 for why the
  second one matters to your reported coverage.

### 13.4 Disk usage is proportional to swept host count

Resume state now occupies disk space proportional to the batch count, not a single
file per scan as before. The batch count is `ceil(total_hosts / 1024)`: a /16 (~65,000
hosts) produces roughly 64 batch files; a /12 (~1,048,576 hosts) produces roughly
1,024.

Each batch file holds that batch's open-ports list plus one small advisory record per
non-responsive host — not raw nmap XML/stdout. The advisory records dominate the
footprint on a sparse network, at roughly 190 bytes per non-responsive host: a fully
dark 1024-host batch produces a file of about 190 KB, so a /20 costs well under 1 MB
and a /16 roughly 12 MB in total. Dense networks produce *smaller* files, since a
responsive host generates no advisory record.

Those advisory records are what let a resumed scan report the same coverage as an
uninterrupted one. They are the same "undetermined host" entries that appear in the
scan summary's `Hosts undetermined` count and, in the scan's findings, as INFO
`Informational protocol observation` findings with the detail `liveness pre-pass: no response`.
Without them cached, a resumed run would silently under-report its own scope by one
batch's worth of hosts for every batch it skipped — the report would look like a
completed smaller scan rather than an interrupted larger one. If you need to reclaim
the space, delete the cache directory rather than individual files (see below); the
cost is a re-probe, never a wrong number.

Batch cache files are read back with a 720-hour (30-day) TTL. After 30 days, a batch
file is treated as expired and ignored on resume — that batch is re-probed instead of
skipped. `{output_dir}/.cache/` can be deleted at any time; the only consequence is
that a subsequent resume re-probes the batches whose cache files were removed. Deleting
it never corrupts or blocks a scan.

### 13.5 Cache files carry the discovered inventory

The per-batch cache files under `{output_dir}/.cache/` contain the discovered
host/port inventory for their batch **and the address of every non-responsive host in
it** — in effect, a full record of which addresses were swept and which answered. They
live in the same `{output_dir}` that already holds the CBOM, the delivered report, and
(at the config template's default `db_path`) the SQLite DB. Apply the same handling
(storage, retention, access control) to `{output_dir}/.cache/` that you already apply
to the rest of the output directory — it is not a separate trust tier.

### 13.6 Limitation: resume assumes an unchanged target scope

Batch numbering is a pure ordinal over the expanded target list computed at scan
start. Resume assumes the target scope is unchanged since the original scan. If
CIDRs, include-IPs, or `exclude_ips` are edited between the original run and the
resumed run, batch alignment is **undefined** — the resumed scan may restore the
wrong hosts' results under the wrong batch numbers, silently corrupting the inventory
rather than merely re-probing extra hosts.

**Safe procedure:** if you need to change target scope, start a fresh scan rather than
resuming. This is the same assumption the pre-existing stage-level resume already
makes; batch-level resume does not add a new class of risk, but it does make the
existing one more granular.

### 13.7 Skip/re-probe decision table

| Batch state | Cache file state | Resume behavior |
|---|---|---|
| Completed (checkpoint row exists) | Present and within the 720h TTL | Skipped — no nmap subprocess is spawned for this batch |
| Completed (checkpoint row exists) | Expired (>720h) or deleted | Re-probed — a checkpoint row alone never causes a skip; a live cache hit is also required |
| Failed with a `RuntimeError` | No checkpoint written | Re-attempted on resume; the batch's error endpoint from the failed attempt is still recorded in the scan artifact |
| Completed (checkpoint row exists) | Present, but written before the advisory records were cached | Skipped, and its open ports are restored, but its undetermined-host records are not — that run's reported `Hosts undetermined` will be low by roughly one batch per such file. Start a fresh scan if the coverage figure matters. |

---

## 14. Ticketing Integration

Jira and ServiceNow ticket dispatch (`quirk ticket create`) is configured under
`docs/configuration.md` §"Jira Ticketing" / §"ServiceNow Ticketing" — that is still the reference
for the `ticketing:` config block and CLI usage. This section covers one operator-visible behavior
change from Phase 178.

### 14.1 One-time ticket re-key (first released in 5.19.0 / IDENT-01)

Finding fingerprints — the dedup key used to decide "have I already opened a ticket for this" —
are now computed from a **normalized** title (`quirk/ticketing/base.py::compute_fingerprint`,
routed through `quirk.compliance.normalize_finding_title`). Before Phase 178 (5.18.0 and earlier),
the fingerprint hashed the raw title text. The normalization drops the label or version that five
container-image finding titles interpolate: `End-of-life <label> in container image`,
`Severely outdated Python cryptography package (<version>) in container image`,
`Outdated Python cryptography package (<version>) in container image`,
`Outdated pyOpenSSL package (<version>) in container image`, and
`Outdated libgcrypt (<version>) in container image`. The table also maps the dashboard's
`"Certificate expiring in {N} day(s)"` title, but `quirk ticket create` reads the scan's
`findings-*.json`, whose certificate-expiry title (`TLS certificate expiring within 30 days`) never
carried a day count, so ticketed certificate-expiry findings keep their fingerprint.

**The affected families are those five container-image titles.** Every other title the scan
writes hashes to the same fingerprint as before.

**What operators will see on the next `quirk ticket create` run:** any finding from those five
families that already has an open ticket will look "new" exactly once, because its normalized fingerprint
no longer matches the fingerprint stored on the existing ticket. Jira stores the fingerprint as a Jira **label**
on the issue (`labels: [fp]`, matched via the JQL `project = "<key>" AND labels = "<fp>"`); ServiceNow stores it in the
incident's **`correlation_id`** field (matched via `sysparm_query=correlation_id=<fp>`). Neither
lookup finds the old-fingerprint record, so exactly ONE duplicate ticket is created per affected
finding. After that single miss, the new fingerprint is stable and dedup works normally on every
subsequent run — this is a one-time event, not a recurring duplication.

No migration is performed against already-issued tickets: QUIRK does not rewrite the
fingerprint stored on existing Jira issues or ServiceNow incidents. If
you want to avoid seeing the duplicate, close the old ticket for that finding manually before
running `quirk ticket create` again; QUIRK will open a fresh one under the new, stable fingerprint.

**This is not a dedup regression.** Two different vulnerable container-image libraries found at
the same host and port still produce two distinct tickets after this change, exactly as before —
fingerprinting deliberately does NOT collapse findings that differ only in which library or
package they name (T-178-01). Only the five container-image titles above changed fingerprint;
everything else that already deduplicated correctly continues to do so.

**Phase 270 re-key: findings that carry an `instance`.** Everything above describes the Phase 178 re-key. Phase 270 adds a second one: the ticket fingerprint now includes a
finding's `instance`, which JWKS, SAML, S/MIME and AD CS findings set (a JWKS key, a SAML certificate, an
S/MIME subject, an AD CS common name). Before, several of these on one host and port shared one title and
therefore one ticket. On the first `quirk ticket create` after the upgrade, each instance-bearing finding
misses its old ticket once and opens one new ticket per instance; the old ticket stays open and stops
receiving rediscovery comments or work notes. Close the old ticket by hand. After that single miss
the new fingerprint is stable. Findings without an `instance` keep their fingerprint.

## 15. Remediation Tracking Scope (first released in 5.19.0 — Phase 179)

Phase 179 changed what a remediation item *is*. Previously, roadmap items were computed fresh on
every scan from live evidence counters and were never stored in the database (only written into
that scan's report files), and
progress could only ever be reported as a boolean (an item is either present in the current
roadmap or it isn't). A remediation item is now a stable, kind-derived ID (e.g.
`plaintext-http-exposure`) with its constituent findings recorded explicitly, per scan, in the
database. That is what makes "6 of 8 verified closed" an expressible fact rather than an
approximation, and fixing the 8th leaves a closure record instead of the item silently vanishing.
A closure is recorded on the scan that observed the fix, and the earlier scan's record of that
finding is marked closed too (see §16, "The four states").

Three things operators should understand about how this tracking behaves:

- **A per-scan scope signature is recorded**, capturing what the scan actually covered — port
  scope, `--profile`, which optional extras were enabled, whether credentials were supplied, and
  which sensors' data is in the scan (none for a CLI scan, so enrolling or removing a sensor
  between two scans does not affect whether they are comparable). Closure
  comparisons are refused outright when two scans' signatures
  don't match, rather than silently comparing scans that covered different ground. A re-engagement
  run with `--profile quick` cannot be misread as having verified — let alone closed — findings
  that only a deeper prior scan actually covered.
- **Probe health is asserted positively, per protocol family, not inferred from the scan exiting
  cleanly.** A scan can exit 0 while a specific probe (SSH, TLS, JWT, etc.) silently produced no
  usable evidence — this is precisely the failure mode a prior integration defect
  demonstrated for SSH. Health is now derived from whether that family actually produced evidence,
  not from the absence of an error.
- **A detected finding is `open`; `not_observed` means nothing was verified.** A finding is never
  inferred `closed` from absence. A finding the scan detected is recorded `open`. `not_observed`
  is kept for items where nothing was checked, such as counter-only roadmap items, and for scans
  stored before this release, which are not rewritten and so still show their detected findings
  as Not Verified (see §16, "The four states"). Never read `not_observed` as "there's nothing
  there".

See `docs/configuration.md` §"Remediation Aliases" for the related `remediation_aliases:` config
key, which lets an operator manually declare that a prior host or IP is now another one. Closure
(and so the burndown) applies it one hop, and only when the target list is unchanged between the
two scans; it does not affect trend deltas.

### Known limitation — sensor-origin findings are excluded from closure tracking

**Closure tracking is scoped to CLI scans.** Findings pushed from a distributed sensor
(`docs/operators-guide.md` §8, Distributed Sensor Deployment) arrive through a different ingestion
path — `quirk/cli/console_cmd.py::_ingest_envelope` — which records `sensor_id` and `segment` on
the resulting `CryptoEndpoint` row but does **not** set `scan_run_id`. The scope signature that
gates closure comparisons is keyed on `scan_run_id`. A row with no `scan_run_id` therefore has no
scope signature and no way to be evaluated for closure.

**What this means in practice:** in a hybrid or fully distributed deployment, sensor-origin
findings will never appear in remediation burndown or closure figures — not because nothing was
found, and not because of a bug, but because sensor pushes were structurally excluded from this
tracking mechanism by design. If you run a
distributed sensor fleet and expect to see sensor-discovered findings close out over time, you
will not — closure figures will only ever reflect CLI-scanned findings. This is worth knowing
*before* you plan a distributed engagement around burndown reporting, not after you notice the
number never moves.

**CLI-scanned findings are unaffected** — everything described above in this section applies to
them fully, regardless of whether the deployment also includes sensors elsewhere.

**Why not synthesize a scope signature for sensor pushes?** A sensor envelope is not a scan — its
port scope, `--profile`, and enabled extras were decided on the sensor at push time and are not
reliably recoverable centrally. Fabricating a signature for it would produce something that looks
structurally present but is semantically empty: it would pass the "scope signature exists"
mismatch check without ever having actually evaluated whether the compared scans were comparable.
That is worse than the current gap, because it would silently masquerade as a valid comparison
instead of visibly declining to compare.

Revisiting this — either by extending scope signatures to a per-sensor keying scheme, or by
permanently accepting the exclusion and surfacing it in reports instead — is an open question,
not a scheduled change.

## 16. Closure Verification (first released in 5.19.0 — Phases 180-181)

Phase 179 gave a remediation item a stable identity and a per-scan record. Phase 180 adds the
piece that identity was missing: a machine-observed decision about whether that item is actually
fixed, computed from two consecutive comparable scans rather than asserted by anyone. Phase 181
surfaces that decision to the operator and the client — this section covers where it now appears
and how the dashboard behaves when there is nothing to show.

### Where it surfaces

Closure state and the remediation burndown appear on the surfaces below. They do not appear in
any markdown file the CLI writes (executive summary, technical findings, scorecard, roadmap) or on
the dashboard's `/print` page, which the dashboard's Export PDF renders:

- **The HTML report (and the PDF printed from it) and the DOCX report** each render a "Remediation
  Burndown" section, per deadline, with an advisory caption — see `docs/report-interpretation.md`
  §16 for how to read it with a client. The technical-markdown renderer has the same section, and a
  test holds its caption byte-identical with the other two, but the CLI never passes it closure
  data, so the `technical-findings-*.md` file carries no burndown and no refusal.
- **The CBOM** carries a `vulnerabilities` array (CycloneDX VEX), one entry per remediation item,
  with `not_observed` mapped to `in_triage` — never `not_affected`. See
  `docs/report-interpretation.md` §16 for the full state-mapping table.
- **The dashboard** shows closure state directly on the **existing roadmap items** it already
  displays, joined by the item's slug — **there is no new tab.** A closure `Badge` appears in the
  roadmap node detail panel (omitted entirely when no closure state is attached), and a
  "Remediation Burndown" table is rendered beneath the existing roadmap graph.

### Dashboard behavior when closure data is absent

A scan with no persisted remediation fingerprints — a scan that predates Phase 179, or one whose
findings feed no fingerprint-tracked remediation item — shows an **explicit "closure state was not
computed for this scan" message** instead of a table of zeros. An operator seeing that message must
not report "all clear"; the panel is telling you closure was not computed, not that nothing needs
fixing. A scan that has fingerprints but no comparable prior scan still shows the table, not this
message (see "the burndown block is empty / says not computed" below).

**Any closure lookup failure degrades the panel to empty and is logged — the endpoint never returns a 500.**
The dashboard's `/api/scan/latest` response reuses the same advisory-only
firewall pattern already used for vendor PQC trends and hardware findings: the lookup runs inside
its own try/except, a failure is logged via `logger.exception(...)`, and the response falls back
to an empty/`null` burndown or closure field rather than raising. This means an advisory-surface
failure can never take down the score view or the rest of the roadmap mid-presentation — the worst
case is a missing badge or an empty burndown block, not a broken page.

### The four states

`ITEM_STATES` in `quirk/intelligence/remediation.py` defines four closure states:

- **`open`** — a finding the scan detected. It is written when the scan is stored.
- **`closed`** — written on the scan that observed the fix, when the finding was present in a
  comparable prior scan and this scan positively rechecked the same host:port and did not find it.
  The earlier scan's record of that finding is also marked closed, so the earlier scan's burndown
  reads the closure as well once the later scan has run. Closed rows are not carried forward: a
  third scan that rechecks the same estate counts only its own rows, which show no closure.
  When a finding closes on a later scan, after a scan that could not recheck it, the scan that
  detected it is marked closed too, and its roadmap item closes once all of that item's findings
  have closed. If every finding of the item is then closed and the closing scan has no item of
  its own, the closing scan gets a closed item, so its CBOM VEX entry reads `resolved`.
  A finding that had resurfaced and closes this way is recorded as reclosed.
- **`not_observed`** — nothing was verified. Counter-only roadmap items use it, and so do scans
  stored before this release, which keep their detected findings as Not Verified and are not
  rewritten. A finding that a scan could not recheck, for example because its port timed out, is
  also written to that scan as `not_observed`. It stays in that scan's burndown, and a later scan
  that rechecks it can usually still close it. The exceptions are listed under "Known limitations"
  below.
- **`resurfaced`** — written to the current scan's record when a finding whose most recent earlier
  record is `closed` is detected again. It is counted as open-like for reporting, but reported as
  its own line rather than folded into `open`, and its closure history is retained.

A finding closes only when all of the following hold:

- The current scan has the same scope as the prior one (see §15).
- Every probe that reported that host:port has a live row at that same host:port in this scan. A
  probe that is healthy elsewhere in the scan does not count. One timed-out, refused,
  unreachable or errored row at the host:port blocks closure for every finding there, even when a
  SAML or JWT probe answered. A mail port that timed out or refused the connection counts the
  same way. Placeholder rows are not evidence of a recheck.
- No row at that host:port is a service the scan could not identify, such as the `UNKNOWN` row
  written when the HTTP probe times out. One such row blocks closure for every finding at that
  host:port, even when another probe there, such as SAML or JWT, answered normally.
- Every probe family that originally reported that host:port was rechecked in this scan. A run
  that reused cached fingerprint results does not count as a recheck.
- The current scan's remediation record was written. If writing it failed, closure is skipped for
  that scan, because a missing record cannot be told apart from every finding being gone.

Plaintext HTTP findings close when the scan's service identification now reports at that port a
service, TLS or SSH, that was not there when the finding was detected, for example TLS after the
port is moved to HTTPS. That still holds after an intermediate scan whose TLS check failed. A
live plaintext HTTP row at the port also counts as a recheck. No plaintext endpoint remaining
elsewhere in the scan counts as an HTTP recheck only together with one of these. A SAML or JWT
row at the port is not evidence that the port stopped serving plaintext.

A finding that a scan could not recheck is carried forward as `not_observed` and judged on the
next scan by every probe that reported its port, in the scan that detected it and in the scan in
between.

In a test of eight plaintext hosts with one moved to HTTPS, the next scan read 7 open and 1
closed for that item, and when all eight were fixed it read 8 closed.

TLS findings close only on deep TLS scans. A fast-mode scan does not produce the evidence needed
to show a TLS finding is gone, so it leaves the finding open (tracked in HORIZON 999.138).

A probe family that is healthy elsewhere in the scan is not enough for one host. A finding closes
only when a live row at its own host:port carries that family's evidence. For a TLS finding that
means the deep TLS enumeration of that host succeeded; if it failed there and the scanner fell
back to a basic handshake, the finding stays `not_observed` even though TLS is healthy on other
hosts. For a plaintext HTTP finding that is still answered by an HTTP row, the row must carry the
service identification. The HTTP-moved-to-TLS or SSH rule above needs no such evidence.

Two cases are deliberate under-claims, listed here side by side so the reason is not a surprise:

- A port that serves both HTTP and SAML closes only when both probes recheck it.
- An errored or timed-out row from any probe at a port blocks every finding there.
- A port whose HTTP probe returned nothing while only SAML or JWT answered stays `not_observed`.
- A finding at a host:port where a probe with no recheck signal also reported, in the prior scan
  or the current one, such as the REST fuzzer, OpenAPI, Vault, AD CS, Kubernetes or cloud
  connectors, does not close, because that probe cannot be shown to have rechecked the port. This also covers a host:port that reported
  HTTP together with the REST fuzzer.

The same plaintext HTTP finding can count under two remediation items (`plaintext-http-exposure`
and `high-impact-findings`), and the burndown places plaintext HTTP in the `unmapped` bucket,
because plain HTTP carries no algorithm. Do not add the item rows together.

**Absence alone never closes an item.** A host that stops appearing in a scan — because it was
decommissioned, because the target list shrank, because a segment of the network was unreachable —
is not evidence anything was fixed. Closure requires the current scan to have positively rechecked
that specific host:port and found the finding gone, not merely to have not seen it.

### Known limitations

These cases can leave a fixed finding reading `not_observed` when it could have closed. Almost none
of them can mark a finding closed that is not fixed. The earlier exception, the email scanner's "Weak cipher suite on email TLS endpoint" reading closed
when TLS 1.3 was enabled and weak TLS 1.2 suites were still accepted
(ledger row 261228-email-weak-cipher-closes-when-tls13-enabled), is fixed in scoring 4.3: broker and
mail findings close only on a `clean` complete suite check of the same port, see "When 'Weak cipher suite
on broker TLS endpoint' closes" in §6.2. The OpenAPI findings never close by themselves. The generic TLS scanner is not affected, as its weak-cipher findings
read every accepted suite.

- **Cached fingerprint results.** A scan that reused cached fingerprint results did not recheck
  the port, so a plaintext HTTP finding whose port moved to TLS in that scan stays `not_observed`.
  If a scan could not recheck a plaintext HTTP finding because the HTTP probe timed out, and the
  next scan finds the port on TLS, the finding closes: it is judged by the scan that detected it.
- **A scan whose closure was refused as a whole.** If closure is not computed for a scan, for
  example because its scope differs from the prior scan or its remediation record failed to
  write, that scan carries no pending findings forward. Findings it did not detect, including
  ones that were `not_observed` before it, drop out of later scans' burndowns and can no longer
  close.
- **Findings carried from scans recorded before this release.** A finding whose only record is a
  `not_observed` row from a scan stored before this release has no record of which probe raised
  it, so it can never close on its own. It stays `not_observed`, whatever later scans see at its
  host:port, until a scan detects it again and writes a real `open` row. From then on the normal
  closure rules apply. A different service answering there, such as SAML or JWT, never closes it.
- **An endpoint that leaves service.** A finding at a host:port that stops answering is carried
  as `not_observed` on every later scan. There is no action to retire it yet.

### Why an item reads `not_observed` — troubleshooting

If a client or colleague asks "why does this say `not_observed` instead of `closed`?", the answer
is one of:

- **The scan predates this release.** Scans stored before this release keep their detected
  findings as `not_observed` and are not rewritten. Rescan to get `open` and `closed` states.
- **No comparable prior scan exists.** This is the first scan of this estate, or no prior scan's
  scope signature matches closely enough to compare against.
- **The scope signature is missing or mismatched.** Port scope, `--profile`, enabled optional
  extras, credential presence, the set of sensors whose data is in the scan, or the target set itself differ between the two scans —
  see `docs/operators-guide.md` §15 for what a scope signature captures. Two scans covering
  different ground are never treated as comparable, no matter how similar the counts look.
  Comparability now also depends on the **target set** — two different estates scanned with the
  same profile are not comparable, even if every other scope dimension matches, which is why the
  target-set digest exists.
- **The relevant probe family was unhealthy.** A specific protocol family (SSH, TLS, JWT, etc.) was
  `no_targets`, `not_run`, or `unhealthy` for the finding's host:port. A scan can exit cleanly while
  one probe family silently produced no usable evidence — probe health is asserted positively per
  family, never inferred from a clean exit.
- **No endpoint was rechecked at that host:port.** The current scan simply did not touch that
  address this run, every row there was a timeout, refusal, placeholder or error, or one of the
  rows there is a service the scan could not identify (`UNKNOWN`).
- **It is one of the known limitations above.** For example, the port changed service while the
  finding was waiting to be rechecked, or a scan in between had its closure refused as a whole.
- **The scan reused cached fingerprint results.** A cached run does not count as a recheck.
- **The host's own probe returned no evidence.** For a TLS finding, the deep TLS enumeration of
  that host failed and only a basic handshake row was recorded.
- **It is a TLS finding and the scan ran in fast mode.** Only deep TLS scans can close TLS
  findings (HORIZON 999.138).

Treat `not_observed` as **"not verified"**, never as **"nothing was found."** Telling a client
"12 items came back clean" when the true state is "12 items were not verified" is the exact
misreading this state exists to prevent. A finding that is still `open` was detected and is still
there.

### Troubleshooting — "the burndown block is empty / says not computed"

This is the same comparability gap as the `not_observed` troubleshooting list above, surfaced at
the whole-scan level instead of the per-item level. A fully fixed estate is not an
empty block: it shows closed rows on the scan that observed the fixes. Check, in order:

- **No comparable prior scan exists** — this is the first scan of this estate, or nothing prior
  matches closely enough.
- **The scope signature is missing, from a different signature version, or differs** — port
  scope, `--profile`, enabled optional extras, credential presence, the set of sensors whose data is in the scan, **or the target
  set** (the scope signature, §15). The report's refusal statement names which of five reasons
  applied: "Closure not computed: no comparable prior scan exists.", "...a scope signature is
  missing on one side of the comparison.", "...the scope signature version differs between the two
  scans.", "...the target-set digest is absent.", or "...scan scope differs from the prior scan."

The exported report (HTML and the PDF printed from it, and DOCX) states
the refusal explicitly rather than showing an all-zero table. The dashboard Roadmap page reads the
closure outcome stored with the scan and shows the same refusal sentence in place of the burndown
table, whether or not the scan stored remediation items. A scan stored before closure outcomes were
recorded reads "Closure state was not recorded for this scan." If you see the refusal message, the
fix is to rerun with a scope that matches the prior scan you want to compare against, not to look
for a hidden toggle.

### There is no closure override

**No flag, config key, or CLI option can mark an item closed.** This is deliberate (CLOSE-01), not
an oversight — an operator under client pressure to "just mark it fixed" has nothing to reach for,
because nothing exists. If a finding needs to be closed, the only path is a rescan that positively
observes it gone under comparable scope.

### `resurfaced`

A `resurfaced` item was `closed` on a prior scan and has now been rechecked and found present
again. It counts toward `open`-style totals (so "how many open items do we have" stays accurate),
but it is reported as its own category — a report reading "2 open + 1 resurfaced" tells you
something "3 open" does not: one of those three was believed fixed and did not hold. The event
history behind a resurfaced item is retained, so a later re-closure is traceable against the full
sequence rather than looking like a first-time fix.

### The EO 14412 deadline catalog

Burndown is computed per named deadline, never as one number. The catalog lives in
`quirk/scanner/pqc_deadlines.py` (`PQC_DEADLINES`) — this guide does not restate the dates as an
independent fact; it points at that module because a client challenging a date needs one source of
truth, not two that can drift apart. As of this writing that catalog carries:

- **Key establishment** — December 31, 2030 (FIPS 203 / ML-KEM), for HVAs and high-impact systems.
- **Digital signatures** — December 31, 2031 (FIPS 186-5 / DSS), for HVAs and high-impact systems.
- **NIST-owned/operated subset** — December 31, 2027, an earlier deadline for a narrower system
  set.
- **FAR contractor amendment** — December 31, 2030, the date by which covered contractors must
  comply with NIST FIPS that incorporate PQC algorithms.

The burndown itself uses the two algorithm-class deadlines (key establishment and digital
signatures) plus the `unmapped` bucket; the two organisation-scoped dates are catalogued but are
not burned down.

Source: Federal Register Vol. 91 No. 121 (2026-06-25), FR Doc 2026-12909, Executive Order 14412.
The catalog is re-verified on a 90-day cadence against that `source_url`, the same cadence as the
QRAMM and CMVP catalogs described in §7.

**CNSA 2.0 dates are a deliberate, documented omission, not a gap that was missed.**
`media.defense.gov` returns HTTP 403 to non-browser user agents, so no CNSA 2.0 date literal has
been added to this catalog or to the burndown. The hardware PQC advisory is separate and does carry
years: its tier text carries 2030 and 2033 targets, shown in the HTML report's "Planning Window"
column and used as the remediation text of the dashboard's hardware advisory findings. Those are
QU.I.R.K.'s own planning windows, not CNSA 2.0 dates: the HTML and DOCX advisory note says "Listed
for post-quantum migration planning only. Planning windows are QU.I.R.K. targets, not NSA CNSA 2.0
deadlines." Do not read them as catalog dates. Do not fill this in from a secondary source — a
transcription error in a compliance-adjacent date is the exact failure class this catalog exists to
prevent. If CNSA 2.0 dates become genuinely needed, they must be re-sourced directly and added with
the same `source_url` discipline the EO 14412 dates already follow.

### Documented limits

Three things burndown and closure will never do, by design:

- **Sensor-origin findings are excluded from closure tracking.** See §15's "Known limitation"
  above — closure is scoped to CLI scans; findings arriving through the distributed sensor
  ingestion path never carry the scope signature closure comparison requires.
- **`evidence_only` items can never close.** Closure operates per constituent finding fingerprint;
  an item with zero constituent fingerprints has nothing to positively recheck, so it can never
  transition out of `not_observed`.
- **Findings whose only algorithm evidence lives in a JSON blob land in the `unmapped` burndown
  bucket**, not silently outside the count. `compute_burndown` reads only a matched endpoint's
  declared columns (certificate public-key algorithm, certificate signature algorithm, cipher
  suite); it deliberately does not re-implement the CBOM builder's protocol-specific JSON parsing a
  second time, so evidence that only exists in a blob resolves to `unmapped` rather than to a
  fabricated deadline. `unmapped` is reported, never dropped.

> **Client Conversation — Closure:**
> "This report's `not_observed` count is not 'nothing found' — it means none of those items was
> verified, either because the scan predates this release or because we could not recheck them:
> this scan's scope differed from the prior one or a probe family came back unhealthy. Items we
> found again are shown as open, not as clean. Nothing here can
> be marked closed by a flag; a finding only closes when we
> positively recheck it and it's gone. And a `resurfaced` item means something we believed fixed
> came back — that's reported separately from ordinary open items so it isn't lost in the count."

---

## 17. Rating Band Severity Floor (Phase 184.4, SCORE-04/SCORE-05)

### What changed for operators

A scan with an open **CRITICAL** finding — for example, an expired TLS certificate —
**completes report generation successfully** instead of halting. Before Phase 184.4 (first
released in 5.19.0), a scan whose numeric score placed it in `EXCELLENT`, `GOOD`, or `MODERATE`
while a CRITICAL finding remained open would fail every report-writing path (CLI, HTML/PDF, DOCX)
with:

```
Report generation halted: executive headline 'EXCELLENT' is inconsistent with 1 CRITICAL
finding(s). Review findings before generating the report.
```

If you have seen this error in the field, it is fixed: Phase 184.4 gave the readiness **band** a
severity floor, so the band shown in the report floors to `FAIR` whenever at least one CRITICAL
finding is open and never disagrees with the findings the report is also showing.

**Since 5.25.0 the number is limited as well.** Scoring v3 applies the same protection to the
score itself: open CRITICAL and HIGH findings set an absolute ceiling that the score is compressed
into — 1 or more CRITICAL at most 34 (`POOR`), 5 or more CRITICAL at most 25, 3 or more HIGH at
most 54, 1 or 2 HIGH at most 69 (the lowest applicable ceiling wins) — and an estate with no
observed hybrid post-quantum key exchange is held to the top of `GOOD` (84). A capped score
always carries its reason, for example "1 open CRITICAL finding — score limited to 32 (computed
93)". The band is derived from the capped number, and the band floor stays in place as a second,
independent guarantee. See `docs/report-interpretation.md` §19, "The Severity Floor," for the
client-facing explanation (its band-only worked example describes the behaviour before 5.25.0).

### Where operators will see it

- **CLI**, **HTML/PDF**, **DOCX**, and the **scorecard** all show a short `Cap reason` annotation
  beside the score/band headline whenever the score or band has been capped — never elsewhere in
  the document, and never present at all when nothing is capped.
- **The dashboard Executive page and the print page** — the same screen the original defect
  (BACK-89) was filed against — now show the cap reason beside the readiness headline. On the
  Executive page it sits directly under the confidence badge; the print page shows it under the
  Overall Readiness score and prints confidence on a separate line below the score row. The
  dashboard computes this score itself, with the same scoring function as the exported report but
  from the scan's stored endpoints and the findings it derives from them, so it is a separate
  computation: nothing checks that the dashboard's cap reason matches the report's.
- No configuration change or migration is required. Historical scan sessions show the corrected
  band in the dashboard the next time they are viewed, because the dashboard recomputes the score
  and band from stored scan data on every request rather than storing them. Report files already
  written to disk are not re-rendered; a new scan writes a new report with the corrected band.

### Troubleshooting

If you still see `Report generation halted` on a current QU.I.R.K. version, that indicates a scan
whose evidence was assembled without its findings list attached to the scoring call — verify you
are running a version that includes Phase 184.4 (5.19.0 or later) and, if the error persists,
capture the full evidence/findings payload for the scan and file it, since the report writers and
the dashboard's scan views pass their findings to the scorer. Since Phase 228,
`quirk sensor merge`'s `Score: N (BAND)` and the Slack drift notification's `Score Band:` header
apply the CRITICAL and HIGH consequence ceilings, like the headline score.

## 18. SPKI Fingerprint Capture and Key Reuse (Phase 191, SPKI-01/SPKI-02)

### What is captured

Every TLS scan (5.21.0 and later) computes a SHA-256 hash of each leaf certificate's SubjectPublicKeyInfo (SPKI)
and stores it on `CryptoEndpoint.cert_spki_fingerprint`. This is captured at TLS certificate parse
only — the two `cryptography` x509 parse sites in `quirk/scanner/tls_scanner.py` (the `sslyze`
path and the stdlib-`ssl` fallback path). Scanners that persist raw `*_scan_json` blobs instead of
individual `cert_*` columns — broker, SAML, ADCS, and similar — are out of scope for this field;
SPKI-01 scopes strictly to TLS endpoints' `cert_*` fields.

Only the leaf certificate is fingerprinted — there is no chain fingerprinting or intermediate/root
hashing.

### Fill path for pre-existing rows

The column is nullable and there is no backfill migration. Computing the SPKI hash requires the
raw certificate bytes, which QU.I.R.K. does not persist; a fingerprint cannot be derived after the
fact from the other `cert_*` fields already stored on a row. The only way to populate
`cert_spki_fingerprint` for an endpoint scanned before this release is to re-scan it — the next
TLS scan against that `(host, port)` writes the fingerprint going forward.

### Sensor push path

`cert_spki_fingerprint` travels the full sensor→console path end-to-end: sensor-side serialization
(`quirk/cli/sensor_cmd.py::_endpoint_to_dict`), the push envelope, and console-side ingest
(`quirk/cli/console_cmd.py::_ingest_envelope`), which is also the function backing the
`POST /api/sensor/push` API route. An older sensor build that does not send the field is tolerated
— `_ingest_envelope` reads it with `.get()`, not a required key, so a missing field ingests as
`NULL` rather than raising an error. This matches the existing version-skew, warn-only policy for
sensor pushes. Since 5.30.1 it is one of many columns on that path, not a special case:

A sensor push carries every `CryptoEndpoint` data column except three the console assigns itself:
`id` (the console's own row number), `push_payload_id` (the console stamps which push a row came
from) and `scan_run_id` (the console attaches the pushed rows to the fleet scan it creates). That
includes the scan error and its category, the service detail, the sslyze fallback marker, every
protocol's JSON payload, the TLS enumeration fields and the certificate fields such as
`cert_spki_fingerprint`. The set of columns is read from the database model, so a column added in
a later release is pushed without a separate change. Empty values are left off the wire rather
than sent as nulls. JSON payloads and certificate subject and issuer text travel unchanged; other
text has Windows path separators normalised to forward slashes.

An older sensor still ingests: a 5.30.0 sensor's rows arrive without the newer fields and those
columns stay empty on the console. Upgrade sensors and the console together to get the full
picture.

`quirk sensor push` and `quirk sensor export-results` check the envelope size before sending. If
it is over the console's limits of 10 MB compressed or 20 MB uncompressed, the command exits with
code 6 and a message naming the size and the limit; nothing is sent, written or spooled, because
the console would reject the same payload on every retry. A container-registry sensor scanning
several hundred images is the case most likely to approach the limit. Ordinary scans use a small
fraction of it.

### Where key reuse appears

Key reuse — TLS endpoints sharing an identical SPKI fingerprint — is derived at report-generation
time by a `GROUP BY cert_spki_fingerprint HAVING COUNT(*) >= 2` query
(`quirk/intelligence/key_reuse.py::compute_key_reuse_clusters`); there is no stored cluster table
or denormalized "is shared" column to keep in sync. The resulting "Key Reuse" section renders in
the CLI technical markdown, the HTML report, and the DOCX report, and covers the reported scan
only: other engagements' scans in the same database never appear in it. The dashboard's Exposure
Map page also draws key-reuse clusters, scoped to the displayed scan the same way; no report or
dashboard page lists key reuse across scans. Each endpoint (`host:port`) counts once, so an
endpoint recorded twice, or rescanned, never forms a cluster with itself; a server recorded once
by IP address and once by hostname still counts as two. It is advisory-only and never affects the readiness score; see
`docs/report-interpretation.md` §21 for the client-facing explanation of how to read it.

## 19. Finding Storyline Drawer (Phase 202, first released in 5.25.0 — STORY-01/STORY-02)

Every row in the dashboard findings table has a `Storyline` button in its rightmost column. Opening
it is fully keyboard-operable: `Tab` to the button and press `Enter` (or click it), and a drawer
opens in place without leaving the findings view. Pressing `Escape` closes the drawer and returns
focus to the row's `Storyline` button, so keyboard navigation is never lost.

Every finding's `Storyline` opens, including identity-protocol (Kerberos, SAML, DNSSEC), container,
email, broker and code-signing findings, because the drawer resolves a finding by an internal
finding key rather than by its endpoint ID.

In brief: the drawer shows the finding's narrative (when the algorithm-keyword catalogs have one —
most findings legitimately do not, and a blank narrative is normal, not an error) plus its
score-lift attribution — the owning remediation theme's total lift, conditioned on every finding in
that theme being resolved, never this one finding's individual share. See
`docs/report-interpretation.md` §25 for the full explanation of the theme framing, why most
findings show no narrative, and the one-theme display rule.

---

## 20. Browser E2E Tests (Phase 207, first released in 5.25.0 — COV-05, COV-10)

Six UAT cases are structurally impossible to cover with the jsdom-based dashboard test runner —
they need a real browser engine. They are now covered by real Playwright tests:

| Case | What it proves |
|---|---|
| `UAT-7-01` | The dashboard SPA mounts — no blank screen, no console errors on first load |
| `UAT-7-32` | Zero console errors across all seven routes, plus the CBOM Table/Graph switch |
| `UAT-7-17` | Clicking **Export PDF** yields a genuinely valid downloaded PDF |
| `UAT-88-03` | The six score-decomposition rows survive HTML-to-PDF conversion, asserted by value |
| `UAT-7-23` | The sidebar collapses at the 1024px breakpoint — asserted as **measured** `aside` box width (240px / 48px), never as the `class` attribute |
| `UAT-7-29` | A real Cytoscape node drags and its visible edge's endpoint follows **mid-drag**, not merely after release |

They live in `tests/test_browser_e2e.py` and `tests/test_pdf_decomposition_render.py`, with shared
setup in `tests/browser_e2e_harness.py`. `tests/test_browser_e2e.py` also holds later additions that
need a real browser: `test_222_export_pdf_carries_colophon_logo` and two keyboard-scroll nodes,
`test_kbd_01_keyboard_only_table_region_scroll` and its control.

**`UAT-7-23` and `UAT-7-29` (Phase 207.1, COV-10) each ship with a dedicated red-proof control
node** — `test_uat_7_23_control_no_viewport_change` and `test_uat_7_29_control_no_mousedown`. A
control performs the identical mount and setup with only the triggering interaction omitted (no
viewport resize; no `mouse.down()`) and asserts the observed value stays unmoved. Its purpose is to
prove the main test's assertions are capable of failing — a green result on a test that would also
be green if nothing happened is the vacuous-pass trap this module's own D-04 exists to catch. Each
control is its own pytest node with its own PASS/FAIL line, not a comment or sub-assertion inside
the main test.

### Running them locally

One-time setup (it downloads Chromium; on macOS the browser and its headless shell take about
0.5 GB on disk):

```bash
.venv/bin/python -m playwright install chromium
```

Then:

```bash
.venv/bin/python -m pytest tests/test_browser_e2e.py tests/test_pdf_decomposition_render.py -q -m ""
```

The `-m ""` is harmless but not needed: `pyproject.toml` sets `addopts = -m 'not slow'`, and
neither file carries a `slow` marker, so the same 11 nodes are collected with or without it.

**Read this before trusting a green local run.** Without that Chromium install these tests
**SKIP** — they do not fail. A green run that never installed Chromium has proven *nothing*, and
that is by far the most likely way to misread this suite. Always confirm a numeric passed count,
and check the skip lines: each one names whether the Chromium executable was actually found on
disk, precisely so an expected "no browser here" skip can be told apart from a transient launch
failure on a machine where the browser *is* installed.

No `npm run build` is needed. The built SPA bundle is committed under `quirk/dashboard/static`, and
its freshness is enforced by the separate `bundle-freshness` CI job.

### How they run in CI

They execute for real in a dedicated **Browser E2E** job, which installs Chromium. That job is
**non-gating** (`continue-on-error: true`) on purpose: browser tests carry a flake class that must
not be able to redden the check every pull request has to pass. Isolation is also the structural
cure for a known root cause — a shared Playwright singleton torn down by an earlier test in the
same process, which had previously quarantined 14 unrelated tests.

In the required **Linux Full Suite** job these same nodes **skip**, because that job deliberately
installs no Chromium. A skip there is not a pass; the coverage claim rests entirely on the Browser
E2E job's real execution, and each case's recorded disposition says exactly that.

One node behaves differently and it is not a fault: `UAT-88-03` can skip in a full-suite run even
where Chromium is installed, because an earlier test in the same process can tear down the shared
Playwright singleton; its skip reason then names TRIAGE-149 Cluster 2. It passes standalone and in
the Browser E2E job, whose run step lists its file first. If you are reading a Linux Full Suite log
and expecting it to pass there, you will think something has broken — it has not.

---

## 21. Command Reference

The CLI covers every scan capability (the dashboard launches `run_scan.py` itself) and is the supported path for automation, scheduling, sensors and repeat engagements; the dashboard is the primary interactive path.

This table was enumerated from the argv dispatch in `run_scan.py`; "CLI only" means no `/api` route of the dashboard backs the command. Every command's flags, values and defaults are listed in the generated [CLI reference](cli-reference.md).

| Command | Purpose | Dashboard counterpart |
|---------|---------|-----------------------|
| [`quirk init`](cli-reference.md#quirk-init) | Generate a starter config.yaml | CLI only |
| [`quirk wizard`](cli-reference.md#quirk-wizard) | Guided scan setup in the terminal (what bare `quirk` used to run); takes no options other than `-h`/`--help` and `--version`, and any other argument exits 2 | New Scan page (`/scan/new`) |
| [`quirk serve`](cli-reference.md#quirk-serve) | Start the QU.I.R.K. web dashboard | This command starts the dashboard |
| [`quirk compliance`](cli-reference.md#quirk-compliance) | Inspect QUIRK's compliance mapping data (FIPS 140-3, HIPAA, ISO 27001, PCI-DSS, SOC 2); actions `status` and `cmvp` | Partial: the Health Check page shows the aggregate compliance freshness check; the per-framework detail is CLI |
| [`quirk compliance status`](cli-reference.md#quirk-compliance-status) | Print per-framework version, last_verified date, and source URL | Partial: the Health Check page shows the aggregate compliance freshness check; the per-framework detail is CLI |
| [`quirk compliance cmvp`](cli-reference.md#quirk-compliance-cmvp) | Inspect the CMVP attestation cache (actions `status` and `refresh`; use only `status`) | CLI only |
| [`quirk compliance cmvp status`](cli-reference.md#quirk-compliance-cmvp-status) | Print CMVP cache freshness and the Active and Historical certificate counts (read-only) | CLI only |
| [`quirk compliance cmvp refresh`](cli-reference.md#quirk-compliance-cmvp-refresh) | Refresh CMVP cache from NIST. **Do not run it**: see the warning below the table | CLI only |
| [`quirk doctor`](cli-reference.md#quirk-doctor) | Pre-engagement health check: Python, nmap, syft and semgrep binaries (informational), compliance freshness, QRAMM module, database, configuration, DNS and dashboard reachability | Health Check page (`/health`) runs the same checks |
| [`quirk schedule`](cli-reference.md#quirk-schedule) | Manage scheduled scans | Schedules page (list, enable, disable, delete); the page cannot create a schedule |
| [`quirk schedule add`](cli-reference.md#quirk-schedule-add) | Add a new scheduled scan | `POST /api/schedules` also creates one, but no page calls it: the Schedules page's Add Schedule sheet only prints this command |
| [`quirk schedule list`](cli-reference.md#quirk-schedule-list) | List all scheduled scans | Schedules page: `GET /api/schedules` |
| [`quirk schedule enable`](cli-reference.md#quirk-schedule-enable) | Enable a scheduled scan | Schedules page toggle: `PATCH /api/schedules/{schedule_id}` |
| [`quirk schedule disable`](cli-reference.md#quirk-schedule-disable) | Disable a scheduled scan | Schedules page toggle: `PATCH /api/schedules/{schedule_id}` |
| [`quirk schedule remove`](cli-reference.md#quirk-schedule-remove) | Remove a scheduled scan | Schedules page delete: `DELETE /api/schedules/{schedule_id}` |
| [`quirk scheduler`](cli-reference.md#quirk-scheduler) | Run the scheduled-scan dispatcher (action `run`) | CLI only |
| [`quirk scheduler run`](cli-reference.md#quirk-scheduler-run) | Start the scheduler dispatch loop; a failing schedule is recorded as a failed run with a reason and the loop continues | CLI only |
| [`quirk qramm`](cli-reference.md#quirk-qramm) | QRAMM model utilities (action `status`); `quirk qramm --help` lists actions, an unknown or missing action exits 2 | CLI only |
| [`quirk qramm status`](cli-reference.md#quirk-qramm-status) | Print the QRAMM model version, last_verified date, days remaining and freshness status | CLI only |
| [`quirk cve`](cli-reference.md#quirk-cve) | Firmware CVE catalog utilities (action `status`); `quirk cve --help` lists actions, an unknown or missing action exits 2 | CLI only |
| [`quirk cve status`](cli-reference.md#quirk-cve-status) | Print the firmware CVE catalog source, last_verified date, days remaining and freshness status | CLI only |
| [`quirk analyze-token`](cli-reference.md#quirk-analyze-token) | Decode and classify a bearer/JWT token; passive: no signature verification, no network requests, no DB writes | CLI only |
| [`quirk token`](cli-reference.md#quirk-token) | Dashboard API token management (actions `generate`, `rotate`, `show`) | CLI only |
| [`quirk token generate`](cli-reference.md#quirk-token-generate) | Generate and persist a new dashboard API token | CLI only |
| [`quirk token rotate`](cli-reference.md#quirk-token-rotate) | Write a new `security.api_token` to the `--config` file; a server reading that file rejects the old token from its next request, but a `QUIRK_API_TOKEN` set in the server's environment takes precedence and stays valid | CLI only |
| [`quirk token show`](cli-reference.md#quirk-token-show) | Show the persisted YAML token (not the env-var value) | CLI only |
| [`quirk export`](cli-reference.md#quirk-export) | Export scan findings to an external destination; needs at least one destination flag; `--siem` exits 0 when every event is delivered (an empty findings list included), 3 when some are and 2 when none are, and an audit-log failure is only a warning | CLI only |
| [`quirk ticket`](cli-reference.md#quirk-ticket) | Create tickets from scan findings (action `create`) | CLI only |
| [`quirk ticket create`](cli-reference.md#quirk-ticket-create) | Create Jira or ServiceNow tickets from the latest (or a named) findings file; exits 0 when every dispatch succeeds (or there are no findings), 3 when some fail and 2 when all fail or the run cannot start; each failure is recorded as failed in the audit log, and an unreachable backend prints one `ERROR: ticketing backend init failed` line | CLI only |
| [`quirk sensor`](cli-reference.md#quirk-sensor) | Distributed sensor management | Sensors page lists enrolled sensors (read-only); every action is CLI |
| [`quirk sensor enroll`](cli-reference.md#quirk-sensor-enroll) | Write the sensor's local `sensor.yaml` (console URL, `sensor_id`, segment, push token, HMAC key); it does not contact the console; the console URL must be `https://`, or `http://` for a loopback host | CLI only |
| [`quirk sensor push`](cli-reference.md#quirk-sensor-push) | Run a local scan and push the results to the console | Sending is CLI only; the console receives pushes at `POST /api/sensor/push` |
| [`quirk sensor export-results`](cli-reference.md#quirk-sensor-export-results) | Export results to a .qpush file for air-gap transfer | CLI only |
| [`quirk sensor merge`](cli-reference.md#quirk-sensor-merge) | Merge sensor data into a unified CBOM and score (see section 8) | Read-only: `GET /api/merge/latest` feeds the Executive page; the merge itself is CLI only |
| [`quirk console`](cli-reference.md#quirk-console) | Console-side management for distributed sensors | Sensors page lists enrolled sensors (read-only); every action is CLI |
| [`quirk console import-results`](cli-reference.md#quirk-console-import-results) | Import a .qpush air-gap file into the console | CLI only |
| [`quirk console enroll`](cli-reference.md#quirk-console-enroll) | Provision a new sensor: write the sensor and token rows and mint a bearer token | CLI only |
| [`quirk console revoke-sensor`](cli-reference.md#quirk-console-revoke-sensor) | Revoke the active token(s) for a sensor | CLI only |
| [`quirk errors`](cli-reference.md#quirk-errors) | Print the QU.I.R.K. operator error code reference | CLI only |
| [`quirk report`](cli-reference.md#quirk-report) | Manage named report branding/template profiles (action `profile`) | CLI only |
| [`quirk report profile`](cli-reference.md#quirk-report-profile) | Save or list report branding/template profiles | CLI only |
| [`quirk report profile save`](cli-reference.md#quirk-report-profile-save) | Save the current config's report branding/template settings as a named profile | CLI only |
| [`quirk report profile list`](cli-reference.md#quirk-report-profile-list) | List saved report profile names | CLI only |
| [`quirk db`](cli-reference.md#quirk-db) | Database maintenance subcommands (action `migrate`) | CLI only |
| [`quirk db migrate`](cli-reference.md#quirk-db-migrate) | Idempotent, additive-only schema migration of an existing quirk.db; without `--db` it migrates the database the dashboard uses (see the note below the table) | CLI only |

**Dashboard triage.**

<!-- cli-triage:start -->
Every top-level command has a recorded dashboard surface or a written reason it has none. `tests/test_cli_triage_gate.py` checks this table against the live CLI, the dashboard routes and `.planning/LEDGER.md`, and prints the counts when it runs; they are deliberately not written here.

| Command | Disposition | Dashboard surface | Reason | Ledger row |
|---|---|---|---|---|
| `quirk serve` | dashboard | `/` | It starts the dashboard itself. | none |
| `quirk wizard` | dashboard | `/scan/new` | The New Scan page is the graphical counterpart of the guided terminal setup. | none |
| `quirk doctor` | dashboard | `/health` | The Health Check page runs the same checks (Phase 251, D-16). | none |
| `quirk schedule` | partial | `/schedules` | The Schedules page lists, enables, disables and deletes schedules but cannot create one: its Add Schedule sheet prints `quirk schedule add`. | `261205-schedule-create-dashboard` |
| `quirk qramm` | partial | `/qramm` | The QRAMM pages run the assessment; `quirk qramm status` (model catalog freshness) has no page. | `261205-qramm-status-dashboard` |
| `quirk sensor` | partial | `/sensors` | The Sensors page lists enrolled sensors; `enroll`, `push` and `export-results` run on the sensor host. | `261205-sensor-enroll-dashboard` |
| `quirk compliance` | partial | `/health` | The Health Check page shows compliance freshness; `status` detail and `cmvp` have no page (`cmvp refresh` is maintainer-only and has corrupted the cache). | `261205-compliance-dashboard` |
| `quirk scheduler` | cli-only | none | A long-running dispatch daemon that the dashboard does not run; the Schedules page cannot tell whether it is running. | `261205-scheduler-status-dashboard` |
| `quirk cve` | cli-only | none | `cve status` reports firmware CVE catalog freshness for operators; no page shows it. | `261205-cve-status-dashboard` |
| `quirk token` | cli-only | none | Mints and rotates the API token the dashboard itself requires (bootstrap); the server refuses a non-loopback bind without it. | `261205-token-dashboard` |
| `quirk export` | cli-only | none | SIEM CEF push from a findings file. | `261205-export-dashboard` |
| `quirk ticket` | cli-only | none | Jira or ServiceNow ticket creation from a findings file. | `261205-ticket-dashboard` |
| `quirk report` | cli-only | none | Report branding and template profiles; RPT-03 forbids dashboard path fields (logo_path, template_dir). | `261205-report-profiles-dashboard` |
| `quirk console` | cli-only | none | Console-side sensor provisioning (enroll, revoke, import-results) on the console host. | `261205-console-dashboard` |
| `quirk analyze-token` | cli-only | none | Takes a live bearer token; a web form would add a secret-handling surface. The CLI is passive and never persists the token. | none |
| `quirk init` | cli-only | none | Writes a starter config.yaml into the operator's working directory; the dashboard configures scans per job and server keys on Settings. | none |
| `quirk errors` | cli-only | none | Error-code reference, also published as docs/error-codes.md. | none |
| `quirk db` | cli-only | none | `db migrate` alters the schema of a database a running server holds open; it must run with the server stopped. | none |
<!-- cli-triage:end -->

**`doctor`, `qramm` and `cve` parse their arguments (Phase 231, QRAMM-20).** All three now parse arguments like the other subcommands. `--help` works at both levels (`quirk qramm --help`, `quirk qramm status --help`, `quirk cve status --help`) and prints usage without running anything. An unknown action or an extra argument is a usage error with exit status 2. `quirk cve status --format=json` now emits JSON (before Phase 231 it printed the text table), and an invalid `--format` value exits 2. Scripts that passed extra arguments to `quirk doctor` now fail with exit status 2; no script in this repository did.

**Never run `quirk compliance cmvp refresh`.** It rewrites the CMVP attestation cache from NIST, and an earlier version of it silently emptied algorithm lists it could not parse (RVW-022, fixed in commit `a7cf302`); re-verify the cache by hand against its source URL instead, and use `quirk compliance cmvp status` for the read-only check.

**Scheduling needs the dispatcher.** There is no `quirk schedule run`; the long-running dispatch loop is `quirk scheduler run`. The dashboard stores, toggles and deletes schedules but never dispatches them, so a stored schedule fires only while `quirk scheduler run` is running.

**When a scheduled run fails (Phase 260).** One schedule's failure does not stop `quirk scheduler run`. The daemon records a failed run with a reason, logs an ERROR line naming the schedule, and goes on to the other due schedules. If the failure cannot be recorded, or a check fails as a whole (for example, the database is locked), the daemon logs an ERROR and tries again at the next check; only `SystemExit` or Ctrl-C stops it. A schedule whose dispatch failed this way is tried again at its next scheduled time, not on every 60-second check. If the failure cannot be written either (for example, the database is locked), the daemon keeps it in memory, retries the write at each check, and still does not start that schedule again before its next scheduled time; until the write succeeds the run can show as `running`. The daemon also checks for stale runs at every check, not only at start-up: a run still `pending` or `running` more than 2 hours after it was dispatched is marked `interrupted`, so a run left behind by a stopped daemon is cleaned up without a restart. Failures still waiting to be written are lost if the daemon stops (ledger row `261210-scheduler-waiting-failures-lost-on-restart`). The reason is stored as `<label>: <detail>`, where the detail is the error text after the same credential scrubbing as other stored errors (`safe_str`, so a message that holds a credential is cut down to the error class name), and the whole reason is cut at 500 characters. If the `--scan-config` file cannot be loaded when the daemon starts (for example, a file that holds only a `scan:` block), the daemon logs a WARNING and starts anyway, and each due schedule then records a failed run until the file is fixed. A file with a field written twice still refuses to start (`QRK-CONFIG-005`, exit `1`).

| Label | When it is recorded |
|-------|---------------------|
| `scan-config-unreadable` | The `--scan-config` file could not be loaded when the schedule was due. |
| `db-path-ambiguous` | Only with `--config :memory:`: the run's database could not be chosen because more than one candidate database exists (see the database note below). Any other daemon resolves its database once at start-up (several candidates exit `2` there), so it never records this label. |
| `dispatch-error` | Any other error while the run was being started or its result saved. A scan that exited `0` stays `completed` even if saving its result fails afterwards. |
| `no-target` | The schedule has no target and the daemon has no `--scan-config`. |
| `config-005` | The scan config has a field written twice (`QRK-CONFIG-005`) at the time the schedule was due. |
| `server-config-unreadable` | The server config could not be read for a run started without `--scan-config`. |
| `launch-failed` | The scan process could not be started. |
| `scan-exit-<rc>` | The scan ran and exited with status `<rc>`. |
| `interrupted` | At scheduler start-up, a run was still pending or running more than 2 hours after it was dispatched (the scheduler stopped before the run finished). |

The `no-target` and `server-config-unreadable` cases are also tried again only at the next scheduled time. The `config-005` case, a scan config that gained a field written twice after the daemon started, still records one failed run on every 60-second check while the condition lasts, not one per scheduled time (ledger row `261209-scheduler-early-failure-paths-record-a-row-every-tick`). The Schedules page shows the reason when you hover over or focus a schedule's `failed` status badge, and `GET /api/schedules` returns it as `last_run_failure_reason` (null unless the latest run failed). `quirk schedule list` shows only the time of the last attempt, not its status or reason.

**Which database `quirk db migrate` migrates.** `--db` wins; otherwise `output.db_path` from `--config`; otherwise the same resolution the dashboard uses: `QUIRK_DB_PATH`, then `./quirk-output/quirk.db`, or a single legacy `./quirk.db` / `./output/quirk.db`. More than one of those files is an error (exit 2) until you set `QUIRK_DB_PATH` or pass `--db`. A path that does not exist is refused with exit 2 (`error: no database at <path>; a database is created by the first scan or by starting quirk serve`); `quirk init` does not create one. A `--config` that cannot be loaded exits 2 with the load error (`error: could not load --config <path>: ...`) instead of falling back to a default database. `--dry-run` works on a database created by an older release and lists the columns a real run would add, and a real run reports the columns it actually added.

**Which database `quirk schedule`, `quirk scheduler`, `quirk export` and `quirk ticket` use (Phase 247).** The same resolution as `db migrate`: `--config` where the command takes one, otherwise `QUIRK_DB_PATH`, otherwise `./quirk-output/quirk.db` (or a single legacy `./output/quirk.db`); several candidate databases exit 2 with the resolver's message and no traceback. Older releases created an empty `./quirk.db` for these commands. If you have a stray one beside `./quirk-output/quirk.db`, set `QUIRK_DB_PATH` to the database you want or move or delete the stray file yourself; QUIRK never deletes it. A scheduler run as a service resolves relative paths against its WorkingDirectory.

**Flag and path gotchas.** `quirk export` and `quirk ticket create` search `./output` for the latest `findings-*.json` unless `--input` or `--output-dir` is given; `quirk sensor enroll` needs the `--sensor-id` that `quirk console enroll` printed; `quirk sensor merge` has no `--output-dir` option.

---

## 22. QRAMM Assessment Tabs: Compliance Map and Scorecard (Phase 231, QRAMM-17/18/19)

The dashboard's QRAMM Assessment page (`/qramm/assessment`; **QRAMM Assessment** in the sidebar opens the organization profile at `/qramm`, and starting or continuing an assessment there opens this page) has one tab per dimension (CVI, SGRM, DPE, ITR), then **Scorecard** and **Compliance Map**. Both of the last two tabs mark how each dimension was assessed, using the same states:

| State | Meaning |
|-------|---------|
| **Scanner-measured** | CVI with at least one answered question. Scored with QUIRK scanner evidence, capped by the scanner coverage ceiling. |
| **Self-assessed** | SGRM, DPE or ITR with at least one answered question. Scored from the answers entered by hand, at full weight (static weight x dimension score / 4) with no scanner ceiling. No scanner evidence backs these scores. |
| **Not assessed** | Any dimension, CVI included, with no answered question, and (Phase 279) any practice area with no answered question, also when other areas of its dimension have answers. The tabs show no score and no maturity level for it, instead of a 0.0 that reads as level 1. |
| **Stale — recalculate** | An answered dimension whose answered-question count, or any of whose answer values, has changed since the score was saved (Phase 234; answer values are compared for scores saved by this version, counts only for older ones). Its saved score no longer describes its answers, so it shows no score, is never shown as Self-assessed and never counts toward a maturity level. It clears when you run **Calculate Score** again. |

A dimension counts as assessed as soon as one of its questions is answered. A score of 0.0 does not make it Not assessed, and a partly answered dimension is assessed. Since Phase 234 the overall QRAMM score averages the assessed dimensions only: a Not assessed dimension is left out instead of counting as 0, and the overall states how many dimensions it rests on, "N of 4 dimensions assessed". With no dimension assessed the overall is pending ("Indeterminate"), never 0.

### Compliance Map tab

- **Calculate Score refreshes the table.** Until the session is scored, the tab shows a banner with a **Calculate Score** button. After a successful Calculate Score the table refetches in place and screen readers hear "Compliance map updated." A failed Calculate Score shows the error line under the button and leaves the table as it was.
- **Assessment column.** Each practice-area row carries a text badge, Scanner-measured, Self-assessed, Not assessed or Stale — recalculate, so the state never depends on colour alone. Scanner-measured and Self-assessed rows show their framework scores. Not assessed rows show "—".
- **Coverage Tiers legend** lists the three badges with a one-line description of each.
- **Footnote.** The table ends with the same sentence the print/PDF page uses:

> CVI rows are measured from QUIRK scanner evidence; SGRM, DPE and ITR rows show self-assessed answers; any practice area with no answered question reads "Not assessed".

### Scorecard tab

- A dimension with no answered question shows a **Not assessed** badge in the Maturity Level column of the Dimension Summary table, and "—" for its Raw and Weighted Score. The stored 0.0 is a placeholder, not a measurement.
- Phase 279: state is also decided per practice area. An area with no answered question reads **Not assessed** on the Compliance Map and `/print` although other areas of its dimension are answered, and it is left out of the framework counts. An unanswered area counts as 0 in its dimension's score (a dimension scores as its weakest area), so a dimension score of 0.0 can sit beside answered areas. When that happens a line names the areas: "Unanswered practice areas count as 0 and set their dimension's score to 0: 1.2, 1.3, 3.2, 3.3." It appears on the Scorecard, the Compliance Map and `/print`, and not when the zero comes from the answers or every area is answered. No QRAMM score, overall or maturity changed. No report file (HTML, PDF, DOCX, markdown, JSON findings) shows QRAMM; only the dashboard and its Export PDF do.
- Not assessed dimensions are left out of the Maturity Distribution buckets, and a line under the buckets reads "1 dimension not assessed" or "N dimensions not assessed".
- An assessed dimension that scores below 1.0 reads **Below Basic** in the Dimension Summary and is counted in the Maturity Distribution's Below Basic row, the same floor the Overall Maturity card uses.
- The Dimension Radar still plots an unanswered dimension at 0. That is unchanged in Phase 231.
- An **Overall Maturity** card, shown once the session has a score, reads the overall score, the maturity level and "N of 4 dimensions assessed" (for example 0.67, Below Basic, "3 of 4 dimensions assessed"). With no dimension assessed it reads "—" and "Indeterminate". The level follows the QRAMM maturity levels (Basic from 1.0, Developing from 1.5, Established from 2.5, Advanced from 3.5, Optimizing from 3.95); an overall below 1.0 reads **Below Basic**, because it is under Basic's own floor. Partly answered dimensions often score 0.0, because a dimension's score is its weakest practice area and an unanswered practice scores 0, so a 0.x overall is common early in an assessment.
- A dimension whose answers changed after the score was saved shows a **Stale — recalculate** badge, "—" for its Raw and Weighted Score, and is left out of the Maturity Distribution. The card's overall itself reads "Stale — recalculate", with no number, maturity level or "N of 4 dimensions assessed", because the saved overall no longer describes the answers either, and the card adds the line "Stale — recalculate: answers changed after this score was saved". Staleness is detected by comparing answered-question **counts**: changing the value of a question that was already answered does not mark the dimension stale, so run **Calculate Score** after any change to the answers.
- A score saved before Phase 234 carries no answer counts, and its stored overall still averaged a Not assessed dimension in as 0. Its overall reads "Recalculate to apply the updated overall" instead of a maturity level, and every answered dimension reads "Stale — recalculate", because newer answers cannot be ruled out. Both clear when you run **Calculate Score**. You see this state on the print/PDF page and on the Scorecard tab, since both read the saved score; the Scorecard loads the session's saved score when the page opens, and a score calculated during the current visit is never replaced by it.
- If the question catalog fails to load, the page shows "The question catalog could not be loaded. Select Reload Questions to try again." with a **Reload Questions** button. The Scorecard then says "The question catalog could not be loaded, so per-dimension progress is unavailable." instead of listing every dimension as not assessed. The Dimension Radar labels a dimension that was not assessed "(not assessed)" on a second line by its name (above it on the top axis, so it never runs into the grid), and the Compliance Map tab shows "Scores appear after Calculate Score." until a score exists.

### Answering after scoring

The state comes from the live answers and the scores from the last Calculate Score. If you answer a question after scoring, including a dimension's first question, the tabs read that dimension as **Stale — recalculate** until you run **Calculate Score** again, because its saved score no longer matches its answers. Re-run Calculate Score after answering more questions.

### Print / PDF

The dashboard's Export PDF (the `/print` page) uses the same states in its QRAMM section: an Assessment column on the Dimension Scorecard, an "Overall maturity" line that ends with "N of 4 dimensions assessed" (or reads "Stale — recalculate" when answers changed after the score was saved, and "Recalculate to apply the updated overall" for a score saved before Phase 234), per-framework counts in place of the old coverage tier, and a chip on every practice-area row. See `docs/report-interpretation.md` §9. Before Phase 231, a print export of a scored session failed to load its QRAMM data. It now reads the persisted score from `GET /api/qramm/sessions/{id}`.
