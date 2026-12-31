# Connector Field Reference

**Last Updated:** 2026-10-13

Every connector that needs more than its `enable_*` toggle, what to put in each field, and the
chaos-lab value that makes it produce findings.

This document is task-oriented and deliberately duplicates nothing:

- [`docs/configuration.md`](configuration.md) is the **YAML reference** — the `connectors` block,
  including the 37 non-secret detail fields the dashboard can set, with types and defaults.
- [`docs/operators-guide.md`](operators-guide.md) §3.1.4 describes **how the Connectors panel
  behaves** in the dashboard.
- This file answers the question neither of those does: *what do I actually type to make this
  connector return findings, and what value does the chaos lab expect?*

It exists because the operators guide's scanner matrix carried `(no dedicated doc yet)` against
the Database and Vault rows, and because the knowledge needed to run a connector was split across
three places — the YAML reference, the chaos-lab profile tables, and the lab's `docker-compose.yml`
for credentials.

---

## The rule this document exists for

**Enabling a connector is not enough.** Seventeen of the twenty-five connectors take *detail
fields* — targets, endpoints, usernames — that render inline beneath the toggle in the dashboard's
Connectors panel once that connector is enabled.

These connectors **do not scan the main target list**. SAML wants an IdP metadata URL. PostgreSQL
wants its own host. S3-compatible storage (the chaos lab's server) wants an endpoint URL. Leave
them blank and:

- the connector probes nothing (S3 falls back to the real AWS endpoint instead),
- the scan still completes successfully,
- the corresponding dashboard tab renders **empty**, and the only explanation is the skip reason
  (for example `connectors.saml_targets is empty`) in the scan's Scan Coverage detail.

The multihost scan config states the consequence directly, in its own words:

> `pg_targets` + scanner credentials are likewise required — `enable_db: true` alone probes
> nothing, which is why the host returned INFO only and POSTGRESQL never reached
> `protocol_counts`.

and, for object storage:

> `aws_endpoint_url` is REQUIRED … Without it the connector never talks to the lab's S3 server, no
> endpoint is classified `S3`, and `_dar_assessed()` … returns False, so **the whole Data at Rest
> domain is dropped from the rollup as UNASSESSED** rather than scoring badly.

That holds for the chaos lab's S3-compatible server. Against real AWS S3 the endpoint URL is left
unset and the connector uses the normal AWS endpoint.

### A dashboard scan does not read your scan YAML configs

`build_job_config_dict` (`quirk/dashboard/api/routes/jobs.py`) composes the job's config **from
scratch** out of the submitted form. It never reads
`quantum-chaos-enterprise-lab/multihost-scan-config.yaml`,
`quantum-chaos-enterprise-lab/scan-configs/config-lab-*.yaml`, or the repo-root `config.yaml`. The
scan settings in those files apply to CLI runs only (`quirk --config <file>`).

Anything a YAML config sets must be re-entered in the form for a dashboard-initiated scan. The
exceptions are two server-policy keys that `POST /api/jobs` itself reads from the server's own
config file (`QUIRK_CONFIG_PATH`, else `./config.yaml`): `security.allow_internal_targets` (see
[Failure modes](#failure-modes-that-are-silent)) and `security.trusted_targets`, the scan-consent
allowlist described in [configuration.md](configuration.md).

---

## Identity tab

### SAML — `enable_saml`

| Field | | Multihost lab |
|---|---|---|
| SAML Targets | **required** | `http://10.80.0.41:8080/simplesaml/saml2/idp/metadata.php` |

The value is a full **metadata URL**, not a host or IP. `10.80.0.41` alone yields nothing. In the
single-host lab, SimpleSAMLphp serves on port **8080**.

### Kerberos — `enable_kerberos`

| Field | | Value |
|---|---|---|
| Kerberos Targets | **required** | `10.80.0.42` (multihost, realm `QUIRK.LAB`) |

Requires `quirk-scanner[identity]` for impacket. Note `[all]` **deliberately excludes**
`[identity]`, so an `[all]`-only install — including the chaos lab's own `mh-prober` image —
cannot scan Kerberos. Install with `pip install -e ".[all,identity]"` as a single resolution
rather than adding `[identity]` incrementally; the `cryptography` downgrade that `[identity]`
causes is recorded in the connector disposition table in [configuration.md](configuration.md).

macOS runs its own KDC on `:88`, so there `lab.sh` publishes the standalone `kerberos` profile's KDC
on host port 10088. `./lab.sh all` skips the profile on macOS unless `LAB_INCLUDE_KERBEROS=1` is set.
This connector always asks port 88, so a scan from a macOS host cannot reach the remapped KDC. The
multihost `mh-kdc` publishes no ports and is unaffected.

### DNSSEC — `enable_dnssec`

| Field | | Value |
|---|---|---|
| DNSSEC Targets | **required** | zone name |
| DNSSEC Resolver | optional | resolver host or `host:port` |

**Disabled in the multihost profile** — no bind9 resolver on that subnet.

### S/MIME — `enable_smime` · AD CS — `enable_adcs`

| Field | | Value |
|---|---|---|
| S/MIME Targets | **required** | LDAP host |
| S/MIME Search Base | **required** | e.g. `dc=example,dc=com` |
| S/MIME Timeout | optional | seconds |
| AD CS Targets | **required** | `ldaps://host` when a username and password are set; `ldap://host` works only without them |
| AD CS Search Base | optional | e.g. `dc=example,dc=com`; the server's `configurationNamingContext` is used when it publishes one |
| AD CS Username | optional | bind DN (password is a credential — see below); without both, the scan binds anonymously |
| AD CS CA Certificate File | optional | server path to the PEM file of a private CA |
| AD CS Timeout | optional | seconds |

Both need `ldap3`, which `quirk-scanner[adcs]` installs (`[all]` includes `[adcs]`).

---

## Data at Rest tab

### Database — `enable_db`

| Field | | Multihost lab | Single-host `database` profile |
|---|---|---|---|
| PostgreSQL Targets | **required** | `10.80.0.30` | `localhost:25432` |
| PostgreSQL Username | optional (defaults to `postgres`) | `finance` | `quirk_scanner` |
| PostgreSQL Database | optional (`pg_scanner_database`; defaults to `postgres`) | `finance` | `quirk_db` |
| MySQL Targets | **required for MySQL** | `10.80.0.111` | `localhost:23306` |
| MySQL Username | optional (defaults to `root`) | `root` | `quirk_scanner` |

Passwords are credentials, not config fields — see [Credentials](#credentials-travel-separately).
Usernames and passwords may be left unset: the scanner then connects as `postgres` / `root` and lets
libpq (`PGPASSWORD`, `.pgpass`) supply an unset PostgreSQL password; an unset MySQL password is
sent as empty (PyMySQL's default).

`enable_db: true` with only `pg_targets` set scans Postgres and silently ignores MySQL. Each
engine has its own target list; neither derives from the main scan targets.

### Object storage — `enable_s3` / `enable_aws`

| Field | | Multihost lab | Single-host `storage-s3` profile |
|---|---|---|---|
| AWS S3/MinIO Endpoint URL | **required** for the lab's S3 server; unset for real AWS | `http://10.80.0.50:9000` | `http://localhost:29000` |
| AWS Region | optional (defaults to `us-east-1`) | `us-east-1` | `us-east-1` |
| AWS Profile | optional | — | — |

Credentials come from the **environment**, not the form. Export before launching the dashboard or
running the CLI:

```bash
export AWS_ACCESS_KEY_ID=minioadmin
export AWS_SECRET_ACCESS_KEY=minioadmin
```

Omitting the endpoint URL when scanning the lab's S3 server drops the **entire Data at Rest domain**
from the readiness rollup as UNASSESSED — the score is then flatteringly high for the wrong reason.

`enable_s3` alone is enough to scan buckets; `enable_aws` is a separate toggle for ACM, KMS,
CloudFront, ELBv2 and RDS, and both read the same `aws_region` / `aws_profile` fields.

### HashiCorp Vault — `enable_vault`

| Field | | Single-host `vault` profile |
|---|---|---|
| Vault Address | **required** | `http://localhost:28200` (single-host) · `http://10.80.0.61:8200` (multihost) |
| Vault Transit Mount | optional | `transit` |
| Verify Vault TLS certificate | optional | off for the dev-mode lab server |

The token is a credential; the lab's dev root token is `root`. Requires `quirk-scanner[cloud]` for
`hvac`. Expected findings: exportable transit key (MEDIUM), RSA<4096 PKI root (HIGH), token auth
(HIGH, always), userpass auth (MEDIUM).

### Azure — `enable_azure` / `enable_blob`

| Field | | Value |
|---|---|---|
| Azure Subscription ID | needed for App Gateway and Blob | subscription GUID |
| Azure Key Vault URLs | needed for Key Vault | e.g. `https://myvault.vault.azure.net`; in the New Scan form this field sits under the Azure connector (`enable_azure`), not Azure Blob |

At least one of the two must be set or the Azure phase is skipped.

**No chaos-lab equivalent.** Azure authenticates ambiently through `DefaultAzureCredential`
(environment variables, managed identity, Azure CLI login, and so on). Live-subscription only.

### Kubernetes — `enable_k8s` · GCP — `enable_gcp`

| Field | | Value |
|---|---|---|
| K8s Provider | **required** | `eks` \| `gke` \| `aks` |
| K8s Cluster Name | **required** for secret-type enumeration | cluster name |
| K8s Namespace | optional | defaults to `default` |
| K8s Kubeconfig Path | optional | server-side kubeconfig file path |
| K8s Context | optional | kubeconfig context |
| GKE Clusters | needed for `gke` | `name@location` pairs |
| AKS Clusters | needed for `aks` | `name@resource-group` pairs |
| GCP Project ID | **required** | project id |

**Live-cluster only** — no chaos-lab profile exists for either.

---

## Motion tab

### Message broker — `enable_broker`

| Field | | Multihost lab | Single-host `broker` profile (`config-lab-broker190.yaml`) |
|---|---|---|---|
| Additional Broker Targets | optional (additive) | `10.80.0.31` | `localhost:29092`, `localhost:29093`, `localhost:25671`, `localhost:25672`, `localhost:26379`, `localhost:26380`, `localhost:29099` |
| Broker Azure Namespaces | optional | — | live Azure Service Bus only |
| Broker SQS Regions | optional | — | live AWS only |

A bare host is valid — the scanner's per-family default ports still apply, and an explicit port is
**added** to that list rather than replacing it.
Broker hosts also come from the TLS-scanned target list and, since Phase 277, from every target host
on which the port scan found any open port, so this field only adds hosts and ports. A host named
here is the only kind (besides a TLS listener or a recorded plaintext Redis) that receives broker
credentials, and the only kind whose TLS row is kept when the broker answers nothing (a broker that
demands a client certificate, for example). Target hosts with no open port are named in one INFO notice.
`localhost:29099` is in the single-host scan config but published by no compose service; it exists
to exercise the advisory raised for an explicitly named target that does not respond.

Requires all three of `sslyze`, `kafka-python` and `redis` to be importable. If any is missing the
dashboard refuses the submission outright rather than degrading.

### Email — `enable_email`

No detail fields. The email scanner probes its own fixed 7-port table (25, 465, 587, 143, 993,
110, 995) on every host where the port scan found a TLS listener or any other open port. Requires
`sslyze`. From scoring 4.3 each port also gets the complete suite check. It makes about 170 to 421 connections per
port on sslyze 6.3.1 and about 15 to 76 on sslyze 7.1.0 (a fresh install gets sslyze 7), inside a 240-second deadline per port; a mail server may throttle or log them (see the
[operators guide](operators-guide.md), "Email scanner").

**The mail hosts must appear in `targets`, and the port scan must find at least one open port on
each** — in the multihost profile that is `10.80.0.120` (Postfix: SMTP/SMTPS/submission) and
`10.80.0.121` (Dovecot: IMAP/POP3 ± TLS). A mail-only host needs one of its mail ports in
`scan.ports_tls`. A target host with no open scanned port is not probed and is named in the INFO
"Email scanner did not probe some target hosts".

---

## Findings tab

### JWT / API endpoints — `enable_jwt`

| Field | | Single-host `jwt` profile |
|---|---|---|
| JWT Targets | **required** | `http://localhost:20001` … `20004` (single-host) · `http://10.80.0.90:8000` … `.93:8000` (multihost) |

**Base URLs, not token URLs.** The connector probes JWKS paths
(`/.well-known/jwks.json`, `/oauth/jwks`, `/.well-known/openid-configuration`) by
concatenating them onto each target, so a target ending in `/token` makes it request
`/token/.well-known/jwks.json` and find nothing.

Also requires `security.allow_internal_targets: true` for any private or loopback IdP —
the JWKS probe runs the SSRF guard on every candidate URL.

### Container images — `enable_container` · Source code — `enable_source`

| Field | | Value |
|---|---|---|
| Container Targets | **required** | image references |
| Source Targets | **required** | local paths |

Both gate on an external CLI binary — `syft` and `semgrep` respectively — not a Python package. The
dashboard reports them unavailable when the binary is absent from `PATH`.

---

## Credentials travel separately

Five flat connector credentials, plus the per-host broker and SNMPv3 credentials, are carried on a
dedicated request-scoped channel, never in the job config as values:

| Credential | Used by | Chaos-lab value |
|---|---|---|
| `pg_scanner_password` | `enable_db` | `finance` (multihost) · `quirk_scanner` (`database` profile) |
| `mysql_scanner_password` | `enable_db` | `hr` (multihost, with user `root`) · `quirk_scanner` (`database` profile) |
| `vault_token` | `enable_vault` | `root` |
| `adcs_password` | `enable_adcs` | — |
| `snmp_community` | `enable_snmp` | `public` |

These are never assigned to a `ScanJob` column, never written to the job's `config.yaml` as values
(only environment-variable names are), and never passed to a logger. They exist only to be injected
into the scan subprocess's environment.

**They therefore do not appear in the Effective config panel.** That is deliberate, not a bug.

---

## Toggle-only connectors

Eight of the twenty-five take no detail fields at all. `enable_snmp` needs only its community
string, which travels as a credential (see the table above). The other seven derive targets from
the main list, gate on an external binary, or are pure behaviour switches:

`enable_email` · `enable_nmap` · `enable_modbus` · `enable_bacnet` · `enable_codesign` ·
`enable_authenticated_mode` · `enable_recurring_otics`

Phase 250 corrected two of those. `enable_codesign` is honoured, from YAML or from the dashboard's Code
Signing switch (which makes the job pass `--inventory-code-signing`), and now has dashboard detail fields
`codesign_targets`, `codesign_search_base` and `codesign_timeout` (1 to 300 seconds); see
[configuration.md](configuration.md). `enable_nmap` is honoured from YAML with an explicit `--discovery`
flag winning, but the Connectors panel offers no switch for it: the New Scan page's top-level "Enable nmap
discovery" checkbox is the only dashboard nmap control. The panel also hides `enable_recurring_otics`
(scheduler-only) and `enable_authenticated_mode` (needs CLI `--auth-*` credential references); an old
client that still sends one of the three inside `connectors` is accepted and the key is ignored.

---

## Failure modes that are silent

### `allow_internal_targets` is server policy, not a form field

SAML, JWKS and OpenAPI-spec fetches to RFC1918 and loopback addresses are gated on
`security.allow_internal_targets` (link-local and cloud-metadata addresses are refused either way). The dashboard form **silently drops** any client-supplied value
(`ScanSubmitRequest` uses `extra="ignore"`).

The server sources it from `QUIRK_CONFIG_PATH`, falling back to `./config.yaml` **relative to the
directory `quirk serve` was launched from**, and defaults to `False` on any resolution failure.

Launching the dashboard from the wrong directory therefore fails safe — silently. Set it in the
config file next to where you launch:

```yaml
security:
  allow_internal_targets: true
```

Note this gates *connector fetches*, not TLS port scanning: a plain TLS scan of a private address
works regardless.

### Never target a whole lab subnet

For the multihost profile, use the 39 explicit `/32`s in `quantum-chaos-enterprise-lab/multihost-scan-config.yaml`.
A recorded sweep of `10.80.0.0/24` returned **2,572 findings** — 254 phantom addresses at 10 INFO
findings each, plus the bridge gateway at `.1` reported as a CRITICAL. The real topology is
unreadable in that output.

### A missing connector dependency usually refuses the scan rather than skipping it

The dashboard availability gate rejects the whole submission at `POST /api/jobs` with a banner
naming the module flag (e.g. `quirk.scanner.email_scanner.SSLYZE_AVAILABLE is False`). It checks
a fixed set of module flags (or a binary) per enabled connector, so some partial installs pass the gate and
the scan degrades instead: Kubernetes without the GKE or AKS SDK (an inaccessible finding), Blob
without `azure-mgmt-storage` (the Blob phase is skipped `missing-extra`, with an advisory row
naming the `cloud` extra), App Gateway without `azure-mgmt-network`, which is a core dependency
(an advisory row says to reinstall quirk-scanner; the subscription leg is dropped, any Key Vault
URLs are still scanned, and with no Key Vault URLs the Azure phase is skipped `missing-extra`),
and the database connector with a driver missing (that engine's targets are not scanned
and a `missing_extra` advisory names the `db` extra; with no configured engine's driver installed,
the phase is skipped `missing-extra`). The probe
is re-run fresh on every call, but module-level flags are evaluated at **import** time — so a
package installed after the server started still reads as missing until `quirk serve` restarts.

### Check Effective config before running

The New Scan page has a collapsed **Effective config** panel directly above the Run Scan button
showing the config the submission will actually produce. Confirm target lists and endpoint URLs
appear there before starting a long scan.

---

## Where these values come from

Field names and required/optional status are enumerated from
`src/dashboard/src/components/ConnectorsPanel.tsx`, the 37-key overlay allowlist in
`quirk/dashboard/api/schemas.py` (`_CONNECTOR_DETAIL_KEY_TYPES`), and the credential registry in
`quirk/config_redaction.py`.

Chaos-lab values are read from `quantum-chaos-enterprise-lab/docker-compose.yml`,
`quantum-chaos-enterprise-lab/multihost-scan-config.yaml`,
`quantum-chaos-enterprise-lab/scan-configs/`, and [`docs/chaos-lab.md`](chaos-lab.md).

When a connector's fields change, regenerate rather than hand-editing this list:

```bash
python -c "from quirk.dashboard.api.schemas import _CONNECTOR_DETAIL_KEY_TYPES as K; print('\n'.join(sorted(K)))"
```
