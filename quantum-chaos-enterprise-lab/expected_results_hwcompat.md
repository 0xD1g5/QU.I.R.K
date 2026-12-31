# Expected Scanner Results — hwcompat Oracle

**Profile:** `hwcompat`
**Phase:** 127 — Hardware Fingerprinting Foundation
**Requirement:** HWCOMPAT-02 (lab-validated fingerprinting)
**Status:** Authoritative oracle for Phase 127 hwcompat chaos lab validation.

Hardware findings are **advisory-only** — no score impact (D-01).
`vendor=Unknown` rows are **never suppressed** (D-06).

Host assumed: `127.0.0.1`

## How to Run

```bash
PROFILE_ARGS="--profile hwcompat" ./lab.sh up
```

---

## Services

| Service | Host Port | Container Port | Protocol | Purpose |
|---------|-----------|----------------|----------|---------|
| hwcompat-ssh | 20221 | 2222 | SSH | OpenSSH banner — unrecognized pattern → vendor=Unknown |
| hwcompat-http | 20222 (default; `HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80` for the documented scan) | 80 | HTTP | HPE-iLO5 management headers → vendor=HPE, model=iLO5 (only when the scanner reaches it on port 80) |
| hwcompat-snmp | 20223 and 161 | 161/udp | SNMP | Cisco IOS sysDescr → vendor=Cisco, fingerprint_method=snmp (the scanner reaches it on 161) |

---

## Profile: hwcompat

```bash
PROFILE_ARGS="--profile hwcompat" ./lab.sh up
```

### hwcompat-ssh — Port 20221 (SSH, Unknown-vendor path)

**Expected result:**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20221 |
| vendor | Unknown |
| model | null |
| fingerprint_method | ssh_banner |
| confidence | low |
| pqc_status | unknown |
| eol_date | null |

**Rationale:**
The `lscr.io/linuxserver/openssh-server:10.2_p1-r0-ls225` image emits a banner of the form
`SSH-2.0-OpenSSH_9.x` (or similar generic OpenSSH version string). No entry in `HARDWARE_MATRIX`
matches this generic pattern — Cisco, Juniper, HPE, and Palo Alto entries require vendor-specific
substrings in the SSH version string that OpenSSH does not include.

Result: `vendor="Unknown"`, `confidence="low"`, `fingerprint_method="ssh_banner"`.

Per D-06, `vendor=Unknown` rows are **never suppressed** — operators see this device in the
advisory report so they can track unidentified endpoints in their environment.

**Updated 2026-12-09 (Phase 259).** The table above holds for a scan without `--enable-snmp`. With
`--enable-snmp` and `hwcompat-snmp` running, this same 20221 row receives the SNMP reading and reads
`vendor=Cisco`, `fingerprint_method=snmp` (see the hwcompat-snmp section); the live Phase 259 scan
produced no separate Unknown row for 20221.

**Corrected 2026-12-30 (Phase 282).** `confidence` read `unknown` here, but the scanner stores `low` for
this row. Measured live on 2026-12-30: scan of `ports_tls: [20221]`, SNMP off, hwcompat on its default ports:
`vendor=Unknown`, `model=null`, `confidence=low`, `pqc_status=unknown`, `fingerprint_method=ssh_banner`
(evidence: `04-hw-after.txt`, Phase 282, untracked). Run it a few seconds after `lab.sh up`: the OpenSSH
container needs a moment, and a scan that starts too early sees an `UNKNOWN` open port instead of SSH.

This service exercises the **unknown-banner code path** (unrecognized SSH banner → fallback Unknown).
A future phase can substitute a custom-built container with a spoofed Cisco banner string
(`SSH-2.0-Cisco-1.25`) for high-confidence positive-path Cisco testing.

---

### hwcompat-http — port 80 for the scanner, 20222 by default (HTTP, HPE positive-vendor path)

**Scan it like this (Phase 282, ORACLE-05).** The scanner probes HTTP management only on ports 80, 443, 8080
and 8443, so the default host port 20222 can never produce this row. Publish the container on loopback port 80
and scan 80 together with the SSH port, with SNMP off:

```bash
HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80 PROFILE_ARGS="--profile hwcompat" ./lab.sh up
```

```yaml
# config-hwcompat-http.yaml
assessment: {name: "hwcompat http", data_classification: "internal", report_owner: "Lab", timezone: "UTC"}
targets:
  cidrs: [127.0.0.1]
scan: {concurrency: 20, ports_tls: [80, 20221]}
connectors:
  enable_email: false
  enable_broker: false
security: {allow_internal_targets: true}
output: {directory: "./hwcompat-out/rep", db_path: "./hwcompat-out/q.db"}
```

```bash
quirk --config config-hwcompat-http.yaml
```

Check first that nothing else listens on port 80 (`lsof -nP -iTCP:80 -sTCP:LISTEN`). Bind loopback, as above: a bare
`80` publishes the page on every interface.

**The row lands on port 20221, not 80.** Hardware fingerprinting runs only for hosts that have an SSH endpoint,
so the row carries the SSH port, and the HTTP management headers on port 80 supply the identity. With HTTP alone
(`ports_tls: [80]`) there is no hardware row. Measured 2026-12-30 (`04-hw-after.txt`): one hardware row,
`127.0.0.1:20221`, `vendor=HPE`, `model=iLO5`, `fingerprint_method=http_mgmt`, `confidence=high`,
`pqc_status=partial`, plus a HIGH "Plaintext HTTP service detected" finding on port 80 and an INFO SSH advisory on 20221.

**Do not add `--enable-snmp` to this scan.** With SNMP on, `hwcompat-snmp` also answers and the HPE row takes the
Cisco firmware `15.2(4)M3`, which is wrong for an iLO. That is scanner behaviour, recorded here and not fixed here.

**On the default port 20222 no scan returns this row.** A scan of `ports_tls: [20222, 20221]` finds plaintext
HTTP on 20222, but the HTTP-management match needs port 80, so SNMP runs and the 20221 row reads Cisco
(`fingerprint_method=snmp`, `confidence=medium`) as in the hwcompat-snmp section. Measured 2026-12-30 with
`--enable-snmp` (`04-hw-after.txt`).

**Expected result (documented scan above):**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20221 (the SSH endpoint; the HTTP service is on 80) |
| vendor | HPE |
| model | iLO5 |
| fingerprint_method | http_mgmt |
| confidence | high |
| pqc_status | partial |
| eol_date | (per HARDWARE_MATRIX HPE-iLO5 entry) |

**Rationale:**
The nginx container serves the following headers on `http://127.0.0.1:80/` when published there (default `20222`):
- `X-Device-Model: HPE-iLO5`
- `Server: iLO/5.0`
- HTML `<title>HPE Integrated Lights-Out 5</title>`

The `/api/system/info` endpoint returns JSON: `{"model":"HPE-iLO5","vendor":"HPE","version":"5.0.0"}`.

The `HARDWARE_MATRIX` HPE-iLO5 entry matches on `X-Device-Model: HPE-iLO5` header →
`vendor="HPE"`, `model="iLO5"`, `confidence="high"` (exact model matched from HTTP header),
`fingerprint_method="http_mgmt"`.

`pqc_status="partial"` — propagated verbatim from the vendor-scoped `HARDWARE_MATRIX` HPE entry by
`_apply_entry()`, which copies the entry's status onto the device without per-model reasoning.

**Updated 2026-09-13.** This row previously read `unsupported`, which never matched what the scanner
actually emitted: the HPE entry has been `partial` since it was written, and `_apply_entry()` has always
copied it verbatim. That pre-existing oracle/catalog drift is corrected here rather than carried forward.

Note the resulting semantics: iLO 5 itself is not PQC-capable, but the catalog holds one entry per
vendor, so an iLO 5 device inherits the HPE-wide verdict. HPE's PQC (CNSA 2.0-aligned LMS for
firmware-update signing) is an **iLO 7** feature and is not TLS transport crypto at all — see the HPE
entry's `notes` in `hardware_meta.py`. Distinguishing per-model status would require the second-entry-
per-vendor change that `quirk/models.py` flags as needing review against the
`VendorPqcTrendEvent` coupling.

`eol_date` is populated from the `HARDWARE_MATRIX` HPE-iLO5 entry per `hardware_meta.py`.

This service exercises the **known-vendor positive code path** (HTTP management header match → HPE).

---

### hwcompat-snmp — UDP 161, published as 20223 and 161 (SNMP, Cisco positive-vendor path)

**Expected result (scan config below, `ports_tls: [443, 20221]`):**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20221 (the SSH endpoint's port; see "Which row carries the SNMP reading" below) |
| vendor | Cisco |
| model | null (the report shows `Unknown`) |
| fingerprint_method | snmp |
| confidence | medium |
| pqc_status | partial |
| remediation_tier | Tier 2 |
| eol_date | null |
| snmp_version | v2c |
| firmware_os_family | IOS |
| firmware_version | 15.2(4)M3 |

**Updated 2026-12-09 (Phase 259).** Corrected from a live scan of this profile (evidence:
`.planning/phases/259-firmware-cve-reach/259-evidence/live-lab/`, untracked). Three values here were wrong
before: the row is not on port 20223, `confidence` is `medium` (not `high`), and `eol_date` is null (no
model is read, and the EOL catalog is keyed by vendor and model, so this row gets no date). The
`remediation_tier`, `snmp_version` and two `firmware_*` rows are new.

**Which row carries the SNMP reading.** The scanner probes UDP 161 on each host that produced an endpoint
and never probes 20223 (see the scan command below). The answer is recorded on the hardware row built
from the host's SSH endpoint, here `hwcompat-ssh` on 20221: that row's vendor becomes Cisco with
`fingerprint_method=snmp`, and its `raw_banner` stays the OpenSSH banner. If the host has no SSH endpoint
(for example `ports_tls: [443]` only), the SNMP sweep creates its own row on port `161` with the same
vendor, confidence, PQC status and firmware values (observed live in Phase 259's staggered rescan,
same evidence directory, `drift.txt`).

**Firmware CVE correlation (Phase 259, HWCVE-01).** The scanner reads the IOS release from sysDescr and
stores `firmware_os_family=IOS`, `firmware_version=15.2(4)M3`. Correlation matches two catalog entries
(`quirk/scanner/hw_cve.py`), at CVE confidence `high`, on the CLI report's Hardware PQC Advisory and in
`/api/scan/latest` `hardware_findings` (the data the dashboard Export PDF renders):

| CVE | Severity | Catalog bound | Why it matches 15.2(4)M3 |
|-----|----------|---------------|--------------------------|
| CVE-2017-12240 | CRITICAL | `affected_before: 15.7` | Clean NVD range: Cisco IOS 12.2 through 15.6 |
| CVE-2016-6382 | HIGH | `affected_before: 15.6(3)` | Matched by the catalog's train-less 15.6(3) bound, an over-approximation (D-04); NVD's CPE list names no 15.2 M-train release |

The report's CVE cell reads `2 CVEs (high)` with links to both NVD entries. A rescan stores the same
reading, so it raises no `cve_delta` drift event.

**sysDescr OID (1.3.6.1.2.1.1.1.0):** `"Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"`
**sysName OID (1.3.6.1.2.1.1.5.0):** `"cisco-sim-hwcompat"`
**sysObjectID OID (1.3.6.1.2.1.1.2.0):** `1.3.6.1.4.1.9.1.1` (Cisco Enterprise OID)

**Rationale:**
The Net-SNMP container (alpine:3.19 + net-snmp) serves the standard SNMP MIB-II OIDs on UDP port 161
(mapped to host port 20223). The sysDescr string `"Cisco IOS Software, Version 15.2(4)M3..."` matches
the `HARDWARE_MATRIX` Cisco pattern (substring `"Cisco IOS Software"` or vendor OID prefix `1.3.6.1.4.1.9`).

The scanner (run with `--enable-snmp`; community string from `connectors.snmp_community`, default `public`) retrieves sysDescr via GET
on OID `1.3.6.1.2.1.1.1.0` → `vendor="Cisco"`, `fingerprint_method="snmp"`, `confidence="medium"`
(the matched catalog token is the bare word `Cisco`, which rates `medium`).

`pqc_status="partial"` — propagated verbatim from the vendor-scoped `HARDWARE_MATRIX` Cisco entry.

**Updated 2026-09-13.** The Cisco entry moved from `unsupported` to `partial` because Cisco Secure
Firewall ASA supports Multiple Key Exchanges for IKEv2 (RFC 9370) from ASA 9.20(1). Cisco IOS 15.2
itself predates that and is not PQC-capable, but as with the HPE row above the catalog is vendor-scoped,
so this simulated device inherits the Cisco-wide verdict.

This service exercises the **SNMP positive code path** (sysDescr OID match → Cisco vendor detection).
Scan command (config-driven, as in `docs/chaos-lab.md` §3.22). SNMP is probed on **UDP 161**
of each scanned host that produced a TLS, SSH or PQC endpoint — the scanner hardcodes that
port, so it reaches the simulator through the lab's `161:161/udp` mapping, not through 20223,
and there is no flag that points it at 20223. Any `scan.ports_tls` entry that yields an
endpoint on the host will do (for example the core lab's 443, or `hwcompat-ssh`'s 20221):

```yaml
# config-hwcompat-snmp.yaml
assessment: {name: "hwcompat snmp", data_classification: "internal", report_owner: "Lab", timezone: "UTC"}
targets:
  cidrs: [127.0.0.1]
scan: {concurrency: 50, ports_tls: [443, 20221]}
connectors:
  enable_email: false
  enable_broker: false
  snmp_community: public   # the default; QUIRK_SNMP_COMMUNITY also sets it
security: {allow_internal_targets: true}
output: {directory: "./hwcompat-out/rep-snmp", db_path: "./hwcompat-out/snmp.db"}
```

```bash
quirk --config config-hwcompat-snmp.yaml --enable-snmp
```

**Community string:** `public` (read-only, hardcoded in snmpd.conf for lab-only use)
**Build:** Local (`build: ./hwcompat-snmp/`), `FROM alpine:3.19` — CHAOS-05 compliant (pinned base image)

---

### hwcompat-snmp — SNMPv3 auth+priv path (Phase 139 SNMPV3-01..04)

As of Phase 139, `hwcompat-snmp` additionally serves a SNMPv3 USM user alongside the
v2c `rocommunity` line above, so both the v3 and v2c-fallback code paths are exercisable
against the same container.

**USM user:** `quirkv3user` — auth protocol `SHA`, priv protocol `AES` (D-02 SHA/AES-only).
Lab-only passphrases are hardcoded in `snmpd.conf` for reproducibility (non-secret test
values, same posture as the `public` community string).

**Expected result — scan configured with the lab's v3 credentials:**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20221 (the SSH endpoint's row, as for v2c) |
| vendor | Cisco |
| fingerprint_method | snmp |
| snmp_version | `v3 auth+priv` |
| snmp_auth_protocol | `SHA` |
| snmp_priv_protocol | `AES` |
| confidence | medium |

**Updated 2026-12-09 (Phase 259).** `port` and `confidence` corrected to match the v2c live run: the
confidence comes from the sysDescr text, not from the SNMP version, and the row attachment is the same.
The v3 path itself was not re-run in Phase 259; the firmware and CVE values are the same as for v2c.

Scan command: the same config as above plus a `connectors.snmp_v3_credentials` entry for
`127.0.0.1` pointing at env vars holding `quirklabauthpass1`/`quirklabprivpass1` (field names
in `docs/configuration.md`); the scanner tries v3 first and only falls back to v2c per host.
SNMP again goes to UDP 161, not 20223:

```bash
quirk --config config.yaml --enable-snmp
```

**Expected result — scan run WITHOUT v3 credentials configured (v2c fallback, unchanged
from the table above):** `snmp_version = "v2c"`, no `snmp_auth_protocol`/`snmp_priv_protocol`
recorded. This is the original, still-supported code path — `hwcompat-snmp` never requires
v3 credentials to produce a positive vendor match.

**Expected result — scan configured with WRONG v3 credentials against this container:**
`snmp_version = "v3-failed-fell-back"` (D-03) — a real authentication failure, distinct from
both `"v2c"` (no v3 attempted) and `"v3-protocol-mismatch"` (target only offers a weaker
protocol than requested; not reproducible against this container, which only offers
SHA/AES — that state is exercised via unit tests / mocked probes per 139-02/139-03).

**Updated 2026-12 (Phase 252).** The expected tables above are unchanged. Four behaviours now apply
to the hwcompat-snmp rows: (1) SNMP fingerprinting needs `--enable-snmp` as well as the bulk sweep, so
a scan without the flag sends no SNMP packet; (2) a host that does not answer SNMP and has no other
hardware row stores no row; (3) an SNMP-only row carries a computed remediation tier from
`assign_tier()` rather than `Tier N/A`; (4) an `authNoPriv` USM user is labelled `v3 authNoPriv`
(the lab's SHA+AES user remains `authPriv`). Item (4) was an expectation until 2026-12-10, when Phase 261
measured it live against the `quirkv3authonly` user below.

---

### hwcompat-snmp — SNMPv3 authNoPriv path (Phase 261)

As of Phase 261 (D-07), `hwcompat-snmp` serves a second SNMPv3 USM user next to the unchanged
`quirkv3user`. No service, port or profile changed, so `lab.sh` needs no edit.

**USM user:** `quirkv3authonly`, auth protocol `SHA`, no privacy (`rouser quirkv3authonly auth`).
Its lab-only passphrase `quirklabauthpass2` is hardcoded in `snmpd.conf`. It is a non-secret test
value, with the same posture as `public` and `quirkv3user`'s passphrases.

**Expected result, scan configured with the auth-only credential** (`username: quirkv3authonly`,
`auth_protocol: SHA`, `auth_key_env` naming a variable that holds `quirklabauthpass2`, no
`priv_key_env`). Measured live on 2026-12-10:

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20221 (the SSH endpoint's row) |
| vendor | Cisco |
| fingerprint_method | snmp |
| snmp_version | `v3 authNoPriv` |
| snmp_auth_protocol | `SHA` |
| snmp_priv_protocol | *(empty)* |
| confidence | medium |
| remediation_tier | Tier 2 |

**Dashboard:** the Hardware tab's SNMP badge for that row reads `v3 authNoPriv` in the amber
`--status-warning` colour, in both light and dark themes.

**Expected result, `quirkv3user` requested at authNoPriv** (its auth key only, no `priv_key_env`):
the agent refuses the request (`authorizationError`, since the user is `rouser ... priv`).
`snmp_version = "v3-failed-fell-back"`, with no auth or priv protocol recorded. The v2c fallback
then identifies the host (vendor Cisco, fingerprint_method snmp, confidence medium). The scanner
never labels a refused request as a v3 session. Before the Phase 261 fix (ledger
`261210-snmpv3-refusal-reported-as-authenticated-session`), this case was labelled
`v3 authNoPriv` with vendor Unknown.

The auth+priv user still yields `v3 auth+priv` (SHA, AES), as in the table above.

---

### hwcompat-snmp — ARP-walk / SNMP-confirmed bridge evidence (Phase 140 BRIDGE-01/04)

As of Phase 140, `quirk.scanner.snmp_scanner.walk_arp_table` / `_confirm_bridge_evidence`
can be empirically exercised against this same container — no new lab service, port, or
config was required (A3 resolved: the container's kernel ARP cache is **not** empty even
on a freshly started container, because Docker's bridge networking establishes an ARP
entry for the default gateway as soon as the container's network namespace is created).

**Empirical result (live run, 2026-07-31, against the running `hwcompat` profile):**

```python
walk_arp_table('127.0.0.1', community='public', v3_credential=None, timeout=2)
# -> [('172.18.0.1', '<6-byte MAC octet string, hex 7ef16ee1cac0>')]
```

| Metric | Observed |
|--------|----------|
| `ipNetToMediaTable` entries returned | 1 (the container's default-gateway ARP entry, `172.18.0.1`) |
| Raw walk latency (`walk_arp_table`) | ~0.022s |
| End-to-end latency (`_confirm_bridge_evidence`, includes JSON encode + persist) | ~0.041s |
| Configured per-probe `timeout` | 2s |
| Overall wall-clock budget (`timeout * _ARP_WALK_TIMEOUT_FACTOR`) | 10s |
| Headroom | ~244x under budget |

**Calibration outcome:** No change to `_ARP_WALK_MAX_ENTRIES` (500) or
`_ARP_WALK_TIMEOUT_FACTOR` (5) was needed — observed latency against the live lab target
is two orders of magnitude below the existing budget. `bridge_evidence_json` populates
correctly (non-empty, single ARP entry, JSON-serializable, well under the 8192-byte cap)
and `bridge_confirmed_at` is stamped. **No hwcompat-snmp compose/port/service/seed change
was required for this validation** — lab.sh and the compose profile set are unchanged.

This validates BRIDGE-01/BRIDGE-04's sensor-side evidence-collection leg end-to-end against
a live target, closing assumptions A2 (walk-boundary behavior) and A3 (lab ARP-table
availability) from `140-RESEARCH.md`.

---

## CBOM Component Hierarchy

As of Phase 134 (CBOM-01), each hardware endpoint in the CBOM is represented as a
**DEVICE → FIRMWARE** component pair rather than a flat FIRMWARE component.

### Structure

```
ComponentType.DEVICE  (identity/summary layer)
  bom_ref:    hw/device/{host}:{port}
  name:       "{vendor} {model}"  e.g. "Cisco ASA-5506"
              (fallback: "Unknown Device at {host}:{port}" when both vendor and model are "Unknown")
  properties: quirk:hw-tier = remediation_tier value
  components:
    ComponentType.FIRMWARE  (operational-detail layer)
      bom_ref:    hw/firmware/{host}:{port}
      name:       hw:{host}:{port}  (IPv6: hw:[{host}]:{port})
      properties: quirk:hw-vendor
                  quirk:hw-model
                  quirk:hw-pqc-supported
                  quirk:hw-remediation-tier
                  quirk:hw-bridge-status   (conditional — only when bridge_status is non-null)
                  quirk:hw-snmp-oid        (conditional — only when snmp_sysdescr is non-null)
```

### Example (hwcompat-http HPE iLO5)

DEVICE bom_ref: `hw/device/127.0.0.1:20221`
DEVICE name: `HPE iLO5`
FIRMWARE bom_ref: `hw/firmware/127.0.0.1:20221`
FIRMWARE name: `hw:127.0.0.1:20221`

**Corrected 2026-12-30 (Phase 282).** These refs read 20222. The device row carries the SSH port 20221 (see the
hwcompat-http section); the device bom_ref `hw/device/127.0.0.1:20221` and name `HPE iLO5` are from the CBOM of the
documented scan, and so is the firmware child `hw/firmware/127.0.0.1:20221`.

### Example (hwcompat-snmp Cisco IOS)

DEVICE bom_ref: `hw/device/127.0.0.1:20221`
DEVICE name: `Cisco Unknown`
FIRMWARE bom_ref: `hw/firmware/127.0.0.1:20221`
FIRMWARE name: `hw:127.0.0.1:20221`
FIRMWARE property `quirk:hw-snmp-oid`: `1.3.6.1.4.1.9.1.1` (Cisco Enterprise OID)
FIRMWARE property `quirk:hw-snmp-version`: `v2c`
FIRMWARE property `quirk:hw-cve-ids`: `CVE-2017-12240,CVE-2016-6382`
FIRMWARE property `quirk:hw-cve-confidence`: `high`

**Updated 2026-12-09 (Phase 259).** Copied from the live CBOM (`cbom-hardware.json` in the Phase 259
live-lab evidence). The bom_refs carry 20221, the port of the row the SNMP reading is attached to (see
the hwcompat-snmp section), not 20223, and the name is `Cisco Unknown` because no model is read. With
no SSH endpoint on the host, the sweep row's refs end in `:161` instead.

### Example (hwcompat-ssh Unknown vendor)

DEVICE bom_ref: `hw/device/127.0.0.1:20221`
DEVICE name: `Unknown Device at 127.0.0.1:20221`
FIRMWARE bom_ref: `hw/firmware/127.0.0.1:20221`
FIRMWARE name: `hw:127.0.0.1:20221`

---

## Advisory-Only Note

Hardware findings do not enter `SCORE_WEIGHTS` or `compute_readiness_score()` (D-01).
They appear in the advisory section of the QUIRK report only.

The hwcompat lab profile validates all three code paths in `hardware_scanner.py`:
1. **Unknown path** (hwcompat-ssh): unrecognized banner → `vendor=Unknown`, never suppressed
2. **Known-vendor path via HTTP** (hwcompat-http, published on port 80): HTTP header match → `vendor=HPE`, `model=iLO5`, on the 20221 row
3. **Known-vendor path via SNMP** (hwcompat-snmp): sysDescr OID match → `vendor=Cisco`, `fingerprint_method=snmp`, with the
   IOS release read for firmware CVE correlation (Phase 259)

---

## Image Notes

| Service | Image | Tag | CHAOS-05 Compliant |
|---------|-------|-----|---------------------|
| hwcompat-ssh | lscr.io/linuxserver/openssh-server | 10.2_p1-r0-ls225 | Yes (pinned) |
| hwcompat-http | nginx | 1.28.0 | Yes (pinned) |
| hwcompat-snmp | local build (`./hwcompat-snmp/`) | FROM alpine:3.19 | Yes (pinned base image in Dockerfile) |
