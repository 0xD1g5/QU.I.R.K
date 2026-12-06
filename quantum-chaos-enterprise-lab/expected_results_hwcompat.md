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
| hwcompat-http | 20222 | 80 | HTTP | HPE-iLO5 management headers → vendor=HPE, model=iLO5 |
| hwcompat-snmp | 20223 | 161/udp | SNMP | Cisco IOS sysDescr → vendor=Cisco, fingerprint_method=snmp |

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
| confidence | unknown |
| pqc_status | unknown |
| eol_date | null |

**Rationale:**
The `lscr.io/linuxserver/openssh-server:10.2_p1-r0-ls225` image emits a banner of the form
`SSH-2.0-OpenSSH_9.x` (or similar generic OpenSSH version string). No entry in `HARDWARE_MATRIX`
matches this generic pattern — Cisco, Juniper, HPE, and Palo Alto entries require vendor-specific
substrings in the SSH version string that OpenSSH does not include.

Result: `vendor="Unknown"`, `confidence="unknown"`, `fingerprint_method="ssh_banner"`.

Per D-06, `vendor=Unknown` rows are **never suppressed** — operators see this device in the
advisory report so they can track unidentified endpoints in their environment.

This service exercises the **unknown-banner code path** (unrecognized SSH banner → fallback Unknown).
A future phase can substitute a custom-built container with a spoofed Cisco banner string
(`SSH-2.0-Cisco-1.25`) for high-confidence positive-path Cisco testing.

---

### hwcompat-http — Port 20222 (HTTP, HPE positive-vendor path)

**Expected result:**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20222 |
| vendor | HPE |
| model | iLO5 |
| fingerprint_method | http_mgmt |
| confidence | high |
| pqc_status | partial |
| eol_date | (per HARDWARE_MATRIX HPE-iLO5 entry) |

**Rationale:**
The nginx container serves the following headers on `http://127.0.0.1:20222/`:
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

### hwcompat-snmp — Port 20223/UDP (SNMP, Cisco positive-vendor path)

**Expected result:**

| Field | Expected Value |
|-------|---------------|
| host | 127.0.0.1 |
| port | 20223 |
| vendor | Cisco |
| model | (per HARDWARE_MATRIX Cisco IOS entry, or null if not mapped) |
| fingerprint_method | snmp |
| confidence | high |
| pqc_status | partial |
| eol_date | (per HARDWARE_MATRIX Cisco IOS 15.x entry) |

**sysDescr OID (1.3.6.1.2.1.1.1.0):** `"Cisco IOS Software, Version 15.2(4)M3, RELEASE SOFTWARE (fc2)"`
**sysName OID (1.3.6.1.2.1.1.5.0):** `"cisco-sim-hwcompat"`
**sysObjectID OID (1.3.6.1.2.1.1.2.0):** `1.3.6.1.4.1.9.1.1` (Cisco Enterprise OID)

**Rationale:**
The Net-SNMP container (alpine:3.19 + net-snmp) serves the standard SNMP MIB-II OIDs on UDP port 161
(mapped to host port 20223). The sysDescr string `"Cisco IOS Software, Version 15.2(4)M3..."` matches
the `HARDWARE_MATRIX` Cisco pattern (substring `"Cisco IOS Software"` or vendor OID prefix `1.3.6.1.4.1.9`).

The scanner (run with `--enable-snmp`; community string from `connectors.snmp_community`, default `public`) retrieves sysDescr via GET
on OID `1.3.6.1.2.1.1.1.0` → `vendor="Cisco"`, `fingerprint_method="snmp"`, `confidence="high"`.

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
targets:
  cidrs: [127.0.0.1]
scan:
  concurrency: 50
  ports_tls: [443, 20221]
connectors:
  snmp_community: public   # the default; QUIRK_SNMP_COMMUNITY also sets it
```
```bash
quirk --config config.yaml --enable-snmp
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
| port | 20223 |
| vendor | Cisco |
| fingerprint_method | snmp |
| snmp_version | `v3 auth+priv` |
| snmp_auth_protocol | `SHA` |
| snmp_priv_protocol | `AES` |
| confidence | high |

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
`assign_tier()` rather than `Tier N/A`; (4) an `authNoPriv` USM user would be labelled
`v3 authNoPriv` (the lab's SHA+AES user remains `authPriv`).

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

DEVICE bom_ref: `hw/device/127.0.0.1:20222`
DEVICE name: `HPE iLO5`
FIRMWARE bom_ref: `hw/firmware/127.0.0.1:20222`
FIRMWARE name: `hw:127.0.0.1:20222`

### Example (hwcompat-snmp Cisco IOS)

DEVICE bom_ref: `hw/device/127.0.0.1:20223`
DEVICE name: `Cisco <model>` (or model from HARDWARE_MATRIX Cisco entry)
FIRMWARE bom_ref: `hw/firmware/127.0.0.1:20223`
FIRMWARE name: `hw:127.0.0.1:20223`
FIRMWARE property `quirk:hw-snmp-oid`: `1.3.6.1.4.1.9.1.1` (Cisco Enterprise OID)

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
2. **Known-vendor path via HTTP** (hwcompat-http): HTTP header match → `vendor=HPE`, `model=iLO5`
3. **Known-vendor path via SNMP** (hwcompat-snmp): sysDescr OID match → `vendor=Cisco`, `fingerprint_method=snmp`

---

## Image Notes

| Service | Image | Tag | CHAOS-05 Compliant |
|---------|-------|-----|---------------------|
| hwcompat-ssh | lscr.io/linuxserver/openssh-server | 10.2_p1-r0-ls225 | Yes (pinned) |
| hwcompat-http | nginx | 1.28.0 | Yes (pinned) |
| hwcompat-snmp | local build (`./hwcompat-snmp/`) | FROM alpine:3.19 | Yes (pinned base image in Dockerfile) |
