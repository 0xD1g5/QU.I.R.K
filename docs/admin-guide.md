# QU.I.R.K. Administrator Guide

This guide covers deploying a multi-sensor QUIRK console, enrolling sensors using the
two-step workflow, managing per-sensor authentication (issuance, revocation, rotation,
and compromise response), and configuring SNMP hardware scanning with a troubleshooting
checklist. It is intended for IT administrators responsible for day-to-day QUIRK
operations on enterprise deployments.

## Prerequisites

Before following this guide, confirm the following:

- **(a) QUIRK is installed.** If this is a first-time setup, follow
  [Getting Started](getting-started.md) to install and configure QUIRK before proceeding.
- **(b) `[hw]` extras installed** (hardware scanning only). SNMP hardware scanning
  requires `pip install 'quirk-scanner[hw]'`. This extra is **not included** in `[all]`
  because pysnmp is an explicit opt-in. See
  [Operator's Guide §2.2](operators-guide.md#22-optional-extras-matrix) for the full
  optional extras matrix and the install command.
- **(c) Port 8512 connectivity.** The console host must be reachable from each sensor
  host on port 8512 (the default QUIRK console API port). Sensors push scan results
  to the console over this port.
- **(d) Python 3.10+.** This guide assumes a Python 3.10 or higher environment on all
  hosts (CI tests 3.11).

---

## 1. Deploy the Console

Install QU.I.R.K. on the console host. The console is the dashboard server, so it needs
the `[dashboard]` extra; `pip install 'quirk-scanner[all]'` includes it along with the other
optional extras (it excludes `[identity]`, `[api]` and `[hw]`):

```bash
pip install 'quirk-scanner[all]'
```

Start the server. The console binds loopback only by default; to make it reachable over
the network from sensor hosts, set an operator token and pass `--host 0.0.0.0`:

```bash
export QUIRK_API_TOKEN="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
quirk serve --host 0.0.0.0 --port 8512
```

The default port is 8512. QUIRK refuses to start on a network-reachable interface
when no operator token is configured (neither the `QUIRK_API_TOKEN` environment variable
nor `security.api_token` in the `config.yaml` it loads), unless you pass `--insecure`
to explicitly acknowledge a token-less bind on a trusted, firewalled segment. For
reverse-proxy and cloud-hosted console deployments, see
[Operator's Guide §8.1](operators-guide.md#81-provision-the-console).

**Verify reachability.** From a sensor host, confirm the console is accessible:

```bash
curl http://<console-host>:8512/api/health
```

Expect an HTTP 200 response. You can also open the URL in a browser. If the health
check fails, confirm port 8512 is permitted between the sensor and console hosts.

**Fields the sensor operator needs.** When you enroll a sensor (§2), the sensor's
`sensor.yaml` will contain two key fields required for push authentication:

- `console_url` — the base URL of the console (e.g. `https://console.corp:8512`; `quirk serve` itself
  speaks plain HTTP, so an `https://` URL needs a TLS-terminating reverse proxy in front of it)
- `console_api_token` — the per-sensor push credential minted by `quirk console enroll`

---

## 2. Enroll Sensors

Sensor enrollment is a two-step process: first provision the sensor on the **console
host**, then register the sensor configuration on the **sensor host**.

### Step 1 — Console host: mint the sensor token

On the console host, run `quirk console enroll` with a segment label. This provisions
the sensor rows in the console database and prints the per-sensor bearer token to
stdout:

```bash
quirk console enroll --segment <label>
# e.g.:
quirk console enroll --segment segment-a
```

The output looks like:

```text
Bearer token (copy now — shown once, never recoverable):
<per-sensor-token>
```

> **WARNING:** This bearer token is shown **once** and is never recoverable. Copy it
> immediately. Only a SHA-256 hash of the token is stored on the console — the raw
> value is gone after this terminal session. If the token is lost, you must revoke
> the sensor and re-enroll (see §3.2 and §3.3).

The `sensor_id` (a UUID) for this sensor is printed to stderr. Pass it as `--sensor-id`
in Step 2 so the sensor's `sensor.yaml` carries the id the console minted. If you omit
`--sensor-id`, the sensor generates its own random UUID, the console does not recognise
it, and `quirk sensor push` is rejected with HTTP 403.

### Step 2 — Sensor host: write the sensor configuration

On the sensor host, run `quirk sensor enroll` with the console URL, the matching
segment label, the `sensor_id` and the bearer token from Step 1:

```bash
quirk sensor enroll https://<console-host>:8512 \
  --segment <label> \
  --sensor-id <sensor-id-from-step-1> \
  --api-token=<bearer-token-from-step-1>
```

Use an `https://` console URL, with a TLS-terminating reverse proxy in front of `quirk serve`
(see [Operator's Guide §8.1](operators-guide.md#81-provision-the-console)). An `http://` console
URL is accepted when its host is loopback (`localhost`, `127.0.0.0/8`, `::1`), or for any other
host when you pass `--allow-insecure-console` (isolated lab networks). The flag is a separate
choice from `--allow-internal-console`: that one covers private addresses, this one covers the
URL scheme, and neither implies the other. `quirk sensor push` applies the same rule to the
console URL in an existing `sensor.yaml`; to change it, re-enroll with an `https://` URL or with
`--allow-insecure-console`.

The `--api-token` flag writes the console-minted token directly to the
`console_api_token` field in `sensor.yaml`. If you omit `--api-token`, that field is
written as empty and must be set manually before the sensor can push results.
Write the token as `--api-token=<token>`, with `=`: a token that starts with `-` (about 1 in 64
minted by 5.28.2 or earlier) is otherwise read as a new option, and enroll fails with
`argument --api-token: expected one argument`.

**On-prem and RFC1918 console URLs:** Pass `--allow-internal-console` when the console
URL is a private or RFC1918 address:

```bash
quirk sensor enroll https://10.0.0.5:8512 \
  --segment segment-a \
  --sensor-id <sensor-id-from-step-1> \
  --api-token=<bearer-token-from-step-1> \
  --allow-internal-console
```

**`sensor.yaml` default location:**
- Linux: `~/.config/quirk/sensor.yaml`
- macOS: `~/Library/Application Support/quirk/sensor.yaml`
- Windows: a `quirk` folder under `%USERPROFILE%\AppData\Local` (the non-roaming per-user
  config directory that the `platformdirs` library returns)

Use `--config <path>` to write `sensor.yaml` to a custom location (useful in CI or
when running multiple sensors on the same host). After enrollment, the sensor is ready
to push scan results with `quirk sensor push`.

---

## 3. Manage Sensor Auth

### 3.1 Token Issuance

Each sensor authenticates push requests with its own per-sensor bearer token, issued
at enrollment by `quirk console enroll --segment <label>`. The console stores only the
SHA-256 hash of the raw token in the `sensor_tokens` table — the raw token itself is
never persisted anywhere on the console. The only live copy of the raw token is the
`console_api_token` value in the sensor's `sensor.yaml`.

This model means:
- A sensor can be revoked independently without affecting other enrolled sensors.
- If the raw token is lost (e.g. `sensor.yaml` is deleted), the sensor cannot push
  until it is revoked and re-enrolled.

### 3.2 Revoking a Sensor

To revoke a sensor's push access, run on the **console host**:

```bash
quirk console revoke-sensor <sensor_id>
```

`sensor_id` is a positional UUID argument (not a flag). The command stamps
`revoked_at = now` on all active token rows for that sensor and prints:

```text
Revoked token(s) for sensor_id: <sensor_id>
```

The command exits with an error if no active token exists for the given sensor ID.

**Finding the sensor_id:** The sensor_id is printed to stderr at enrollment time.
It is also stored in the sensor's `sensor.yaml` under the `sensor_id` key.

Once revoked, the sensor cannot push results to the console until it is re-enrolled
with a new token (see §3.3).

### 3.3 Rotating a Token

Token rotation is a routine, non-alarming procedure. Use it when cycling credentials
on a scheduled basis or after a token has been inadvertently exposed. The procedure
has three steps:

1. **Revoke the old token** (console host):
   ```bash
   quirk console revoke-sensor <sensor_id>
   ```

2. **Mint a new token** (console host):
   ```bash
   quirk console enroll --segment <original-label>
   ```
   Copy the new bearer token printed to stdout. A new `sensor_id` is also issued and
   printed to stderr.

3. **Re-enroll the sensor** (sensor host):
   ```bash
   quirk sensor enroll https://<console-host>:8512 \
     --segment <original-label> \
     --sensor-id <new-sensor-id> \
     --api-token=<new-bearer-token>
   ```
   This overwrites `sensor.yaml` with the new `sensor_id` and `console_api_token`.

### 3.4 Responding to a Suspected Compromise

If a sensor token is suspected to have been compromised (for example, if `sensor.yaml`
was accessed by an unauthorised party), the response adds a log-review step to the
standard rotation procedure:

1. **Immediately revoke** (console host):
   ```bash
   quirk console revoke-sensor <sensor_id>
   ```
   Revocation takes effect immediately — the sensor cannot push as of this command.

2. **Treat the sensor as untrusted** until re-enrolled with a new token. Do not rely
   on scan results from the compromised `sensor_id`.

3. **Review the console's request log and push audit records** for anomalous pushes
   from that `sensor_id` in the time window before revocation. `quirk serve` logs the
   client address and status of every request, and each push attempt is recorded as an
   audit row (destination `sensor_push`), including pushes refused by the rate limiter
   (status `rate_limited`). Look for unexpected push timing or pushes from unexpected
   IP addresses. The audit row carries the time, status, error summary and source
   address, and, once the sensor is authenticated, the sensor ID; accepted pushes are
   also recorded in the `sensor_pushes` table with their `sensor_id` and receive time.
   Refused pushes from one address are recorded at most once a minute; the next such row
   counts the refusals in between in its error summary.

4. **Re-enroll with a new token** following the same three steps as §3.3.

The difference between routine rotation (§3.3) and compromise response is step 3 —
the log review. If no anomalies are found in the push history, re-enrollment completes
the response.

---

## 3.5 Hardening Environment Variables

These two security controls are configured only by environment variable — there is no config-file
equivalent and no CLI flag, so an operator who does not know they exist cannot switch them on.

| Variable | Default | Effect |
|----------|---------|--------|
| `QUIRK_SENSOR_IP_ALLOWLIST` | unset (no IP restriction) | Comma-separated IPs/CIDRs permitted to authenticate as a sensor. Read by `quirk/dashboard/api/middleware/sensor_auth.py`. With it unset, a valid token is accepted from **any** source address — token possession is the only control. Set it to your sensor subnets for defence in depth alongside the token. |
| `QUIRK_HSTS` | unset (header not sent) | Set to `1`/`true` to emit `Strict-Transport-Security` on dashboard responses. Read by `quirk/dashboard/api/middleware/security_headers.py`. **Only enable behind TLS** — HSTS on a plain-HTTP deployment locks browsers out of a host they cannot reach over HTTPS. |

```bash
export QUIRK_SENSOR_IP_ALLOWLIST="10.20.0.0/24,10.20.1.15"
export QUIRK_HSTS=1        # TLS-terminated deployments only
quirk serve --port 8512
```

Both are read at request time by middleware, so they must be set in the environment of the
`quirk serve` process — exporting them in a different shell has no effect.

See [Configuration](configuration.md) for the other `QUIRK_*` environment variables.

---

## 3.6 Server Settings (dashboard)

An operator who runs `quirk serve` for a team can change ten server-wide settings from the
dashboard's **Server Settings** page (`/settings`) instead of editing `config.yaml` on the host: the five
target-security switches (`security.allow_internal_targets`, `security.trusted_targets`,
`security.allow_cleartext_broker_probe`, `security.allow_insecure_jwks`,
`security.allow_insecure_adcs_password`), the sensor-push switch
(`security.require_current_sensor_push`), notifications, remediation
aliases, and the two hardware retention periods. See [Operator's Guide §3.1.10](operators-guide.md) for the
page itself and [Configuration](configuration.md) ("Dashboard parity") for the keys.

- **A token is required.** The page and its API (`/api/settings`) refuse when `QUIRK_API_TOKEN` is not set.
  Deploy the console with a token before relying on this page.
- **Storage and precedence.** Values are stored in the QUIRK database. The effective value is the admin
  setting, then `config.yaml`, then the default. The server never rewrites `config.yaml`, and an unreadable
  `config.yaml` makes the page refuse rather than guess.
- **Scope.** The values govern dashboard-launched scans and config-less scheduled scans. A CLI scan run with
  its own `--config`, and a schedule created with an explicit scan config, read their own file instead.
- **Audit.** Each change writes one audit row with the token fingerprint (`sha256:` plus the first 12 hex
  characters of the token's SHA-256), never the token or any secret value. Rows are append-only.
- **Notification environment names must start with `QUIRK_NOTIFY_`.** Notification credentials are stored
  as the *name* of an environment variable on the console host, and the server refuses any name without
  that prefix. Otherwise a token holder could point `smtp_host` or a webhook URL at a host they control and
  name any process secret (a cloud key, say) as the credential, and the server would send its value there.
  Create the variables (for example `QUIRK_NOTIFY_SMTP_PASSWORD`) in the environment of the `quirk serve`
  process. Blocks authored in `config.yaml` are unaffected and may use any name.
- **Channels are validated at save.** An incomplete or mistyped channel is a 422. The page shows the
  `config.yaml` notifications layer only when `QUIRK_CONFIG_PATH` is set, the file the scheduler reads.
  When server settings cannot be resolved, job submission and the preview return 503 `DASHBOARD-014`.
- **Saved notification channels cannot reach internal hosts.** `allow_internal` is a `config.yaml`-only
  option on each notification channel (Slack, email, webhook). The page shows it read-only, a save is refused
  if it carries the key, and saving replaces the `config.yaml` block, so a channel saved on the page always
  refuses loopback and private addresses. Cloud-metadata and link-local addresses are refused for every channel
  either way, when the destination is checked before sending.
  To deliver to an internal relay or webhook, set `allow_internal: true` in the channel's `config.yaml` block.
- **Stays in `config.yaml`:** `security.api_token` and `security.cors_origins` (startup-time), file paths,
  report branding, SIEM and ticketing integrations, and install topology.

---

## 4. SNMP Setup

### 4.1 Network Requirements

SNMP hardware scanning requires the `[hw]` extras package, which is **not included**
in `[all]`:

```bash
pip install 'quirk-scanner[hw]'
```

Once installed, enable SNMP scanning and configure the community string under the
`connectors:` block of your `config.yaml` (not under `scan:`, which fails to load), or pass
`--enable-snmp` on the command line:

```yaml
connectors:
  enable_snmp: true          # default: false
  snmp_community: "public"   # default: "public"
```

For SNMPv3 credentials and sample output, see
[Operator's Guide §9.1](operators-guide.md#91-enable-snmp-scanning).

**Network prerequisites:**

- **UDP 161** must be permitted inbound from the QUIRK console/scan host to each
  scan target. SNMP uses UDP — not TCP — so standard TCP firewall rules do not cover
  it.
- **Community string hygiene:** The default `snmp_community` value is `"public"`.
  Change this to match the read-only community string configured on your devices.
  Using `"public"` on networks with a custom community string will cause all probes
  to fail silently.

QUIRK attempts SNMPv3 first (when a per-host or `default` credential is configured), falls
back to SNMPv2c, then to no SNMP, and records the outcome in the SNMP column. That label is
not always the tier that answered: `v3 failed → v2c` is shown whether or not the v2c fallback
answered. An authenticated v3 session without privacy is labelled `v3 authNoPriv`
(rows stored by earlier versions may show it as `v3 noAuthNoPriv`). See
[Operator's Guide §9.1.1](operators-guide.md#911-snmpv3-authpriv-scanning-phase-139) for
configuring per-host SNMPv3 credentials.

### 4.2 Troubleshooting SNMP Probes

SNMP uses UDP — a connectionless protocol that fails silently. When a probe does not
reach a device, or a device does not respond, no error is raised and no exception
appears in the QUIRK output. Instead, hardware devices either appear with
`vendor: unknown` / `model: unknown` in the HardwareInventory section of the
dashboard CBOM tab, or are absent from the output entirely. Hardware rows appear after
the full scan completes, not incrementally — if you check the dashboard mid-scan,
hardware results will not yet be present.

Use the checklist below to diagnose a missing or incomplete hardware inventory.

| Symptom | Check | Fix |
|---------|-------|-----|
| No hardware rows appear at all | Verify `[hw]` extras are installed: `pip show pysnmp` | Run `pip install 'quirk-scanner[hw]'` |
| Devices appear with `vendor: unknown` / `model: unknown` | UDP 161 may be blocked between the QUIRK host and scan targets | Open a firewall rule permitting UDP 161 from the QUIRK scan host to each scan target |
| Devices appear with `vendor: unknown` although UDP 161 is open | Wrong community string — the device drops the request, which looks the same as a blocked port | Set `snmp_community` to the device's configured read-only community (see [operators-guide.md §9.1](operators-guide.md#91-enable-snmp-scanning)) |
| Probes fail on SNMPv3-only devices (no v2c community enabled) | No `snmp_v3_credentials` entry configured for this host | Configure a per-host SNMPv3 USM credential (see [operators-guide.md §9.1.1](operators-guide.md#911-snmpv3-authpriv-scanning-phase-139)) |
| SNMP column shows `v3 failed → v2c` | SNMPv3 was attempted but did not succeed (wrong user or passphrase, or no response); the label does not say whether v2c then answered | Verify the configured `auth_key_env`/`priv_key_env` passphrases match the device's USM user |
| Target absent entirely from hardware results | Scan target is unreachable at layer 3, or produced no TLS, SSH or PQC result (SNMP only probes hosts the scan has already reached) | Verify routing and confirm the host is reachable from the QUIRK scan host, and that the host is included in the configured scan scope |
