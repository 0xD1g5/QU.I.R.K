# QU.I.R.K. Chaos Lab

A Docker-Compose-based crypto-misconfiguration playground used by QU.I.R.K. for end-to-end scanner UAT. Thirty named profiles plus an always-on core baseline cover TLS / SSH / JWT / container / source / cloud / DAR / messaging / PQC chaos scenarios — each with an expected-findings oracle in `expected_results_v4.md` and detailed prose in `docs/chaos-lab.md`.

## Lab certificates

No lab private key or certificate is committed to the repository (Phase 246,
SECH-06; earlier Phase 120-02 for `ca`/`client`). `./lab.sh up`, `./lab.sh all`,
`./lab.sh reset` and `./lab.sh certs` run `scripts/gen_lab_certs.sh`, which
generates, idempotently (a leaf whose key does not match its certificate, or
that does not verify against its CA, is reissued; new pairs are moved into place
only after signing succeeds). It runs on stock macOS LibreSSL and on OpenSSL 3/4,
and an openssl failure prints openssl's own error and exits non-zero:

- the `ChaosLab-RootCA` and the `modern`, `legacy`, `keycloak`, `mtls` and
  `client` leaves;
- the `expired` and `selfsigned` fixtures, expired by construction;
- the `scenarios/` set: RSA-1024, SHA-1, untrusted-CA and missing-intermediate;
- the simpleSAMLphp RSA-1024 IdP certificate (`simplesamlphp/cert/server.{key,crt}`).

Leaf keys are mode 0644 because non-root containers must read them; they are
throwaway fixtures with **no production trust path** and must never be reused
outside the chaos lab. The step-ca gateway set under `certs/stepca/` is a
placeholder set (its own placeholder root and intermediate, valid for years) until
`./scripts/phaseC_stepca_issue.sh` runs against the running `identity` profile
and replaces it with certs issued for 24 hours. The script builds and checks the new
set first, so a failed run leaves the old one as it was. `./lab.sh certs` keeps a valid
set and replaces the whole set once the leaf has expired, does not match its key or
does not verify against `root_ca.crt`, or a CA file is unreadable;
`--project <name>` points the script at another compose project.

Keys committed before Phase 246 remain in git history by decision (no history
rewrite). They are retired: no freshly generated lab trusts any of them. To
re-roll, run `git clean -fdX certs/` in the lab directory (it removes only the
gitignored files and keeps the tracked placeholders), then `./lab.sh certs`.

The `email` and `grpc-tls` profiles have the same gitignored-certs shape:
`labs/email/certs/{postfix,dovecot}.{key,crt}` and
`labs/grpc-tls/certs/grpc-tls.{key,crt}` are auto-generated on first
`./lab.sh up`/`./lab.sh all`/`./lab.sh reset` by `ensure_profile_certs`
(same idempotent guard pattern as `ensure_lab_certs`, D-12/D-13). Run
`./lab.sh certs` to (re)generate every chaos-lab cert — top-level mTLS
CA/client plus the `email`/`grpc-tls` profile pairs — without starting any
containers.

## Quick Start

```bash
# Start the always-on baseline only (10 services: ports 443, 8443, 9443, 10443, 11443, 8444, 8000, 2222, 5555, 12443)
./lab.sh up

# Plain up starts only the core. A PROFILE_ARGS line in a local .env (or PROFILE_ARGS in the shell)
# adds profiles to it; ./lab.sh up <profile> is refused and prints the supported PROFILE_ARGS form.
# The shell beats .env, even with an empty value, so this is always the bare core:
PROFILE_ARGS= ./lab.sh up

# Start every shipped profile (30 named profiles + core)
./lab.sh all

# Start a specific profile
PROFILE_ARGS="--profile identity" ./lab.sh up

# Generate all chaos-lab self-signed certs without starting containers
./lab.sh certs

# List all available profiles (read live from docker-compose.yml)
./lab.sh profiles

# Publish tls-modern's 443 on loopback only (default: every address)
TLS_MODERN_HOST_BIND=127.0.0.1 ./lab.sh up
```

`tls-modern` publishes 443 on every host address by default. If another process already holds 443 on any address (even a loopback alias such as 127.0.0.2), the publish fails; set `TLS_MODERN_HOST_BIND=127.0.0.1` to publish it on loopback only. The CI full suite does this, because some GitHub runners hold 127.0.0.2:443. With a loopback-only publish the service is reachable only from the lab host itself.

## Profile Summary

| Profile | Services / What it ships | Published Ports | Expected Findings | Notes |
|---------|--------------------------|-----------------|-------------------|-------|
| core | tls-modern, tls-legacy, tls-expired, tls-selfsigned, tls-mtls-required, http-on-8444, legacy-http, ssh-alt, unknown-port, tls-slow-proxy | 443, 8443, 9443, 10443, 11443, 8444, 8000, 2222, 5555, 12443 | [Expected Findings](expected_results_v4.md#profile-core) | v4.0; always-on, no `--profile` flag needed; `tls-modern` mounts `nginx/core-modern/nginx.conf` (ECDHE + AEAD suites only, so 443 gives no legacy-suite finding; `MODERN_TLS` is a lab label for its measured findings) |
| phaseA | tls-altport, http-redirect, unknown-port-2, postgres-plain, redis-plain, rabbitmq-mgmt, tls-missing-intermediate, tls-rsa1024, tls-sha1, ingress-sni, whoami | 15001, 18000, 5556, 15432, 16379, 15672, 13443, 14443, 15443, 24443 | [Expected Findings](expected_results_v4.md#profile-phasea) | v4.0 |
| cloud | localstack, localstack-tls, azurite, azurite-blob-tls, azurite-queue-tls, azurite-table-tls | 24566, 21000, 21001, 21002 | [Expected Findings](expected_results_v4.md#profile-cloud) | v4.0 |
| identity | id-postgres, keycloak, keycloak-tls, step-ca, openldap, phpldapadmin, whoami, mtls-gateway | 15449, 19000, 13890, 18082, 16443 | [Expected Findings](expected_results_v4.md#profile-identity) | v4.0 |
| pki | mtls-stepca-gateway, whoami | 17443 | [Expected Findings](expected_results_v4.md#profile-pki) | v4.0; starts whoami itself; no identity profile needed; an IP scan of 17443 returns `mTLS required` (INFO) with the placeholder set's MEDIUM findings |
| jwt | jwt-rs256, jwt-hs256, jwt-rsa1024, jwt-algnone | 20001, 20002, 20003, 20004 | [Expected Findings](expected_results_v4.md#profile-jwt) | v4.1 |
| registry | registry, registry-seed | 20005 | [Expected Findings](expected_results_v4.md#profile-registry) | v4.1 |
| source | gitea, gitea-seed | 20006 | [Expected Findings](expected_results_v4.md#profile-source) | v4.1; clone the seeded repos and scan the local clones: expect SOURCE rows with bundled rule ids such as quirk.python.weak-hash.md5 (see the oracle) |
| ssh-weak | ssh-weak | 20022 | [Expected Findings](expected_results_v4.md#profile-ssh-weak) | v4.1 |
| ldaps | ldaps, ldaps-codesign-seed | 636 | [Expected Findings](expected_results_v4.md#profile-ldaps) | v4.1; bitnamilegacy/openldap:2.6.10-debian-12-r4 (macOS-compat 2026-05-15). v5.1 Phase 95 (LAB-01): code-signing fixture added — `ldaps-codesign-seed` sidecar seeds `uid=codesign-weak` (RSA-1024/SHA-1 + CodeSigning EKU) under `dc=chaos,dc=local`. Idempotent sidecar (`ldapadd -c`, swallows exit 68). Use `--inventory-code-signing` flag to scan. |
| dnssec | bind9-dnssec, dnssec-parent, dnssec-child, dnssec-resolver, dnssec-prober | 15353/udp, 15353/tcp (bind9-dnssec); the split servers publish none | [Expected Findings](expected_results_v4.md#profile-dnssec) | v4.2; parent zone `chaos.local` plus child zones weak (RSASHA1, SHA-1 DS), unsigned, safe and broken (DS matches no key). The zone files are committed and the image copies them; only a manual run of `bind9/generate-zones.sh` changes key tags. `dnssec-parent` (10.90.0.10), `dnssec-child` (.11), `dnssec-resolver` (.12) and `dnssec-prober` (.20) hold the parent and children on separate servers, scanned from inside the network (see the oracle for the command); the prober writes nothing to `quirk-output`. The prober image holds the scanner code: run `up --build` after scanner changes, and `lab.sh up` warns when the image is older than the newest commit under `quirk/`. The BIND image runs under emulation on Apple silicon. Live-verified 2026-12-27 (Phase 276) and 2026-12-30 (Phase 282). |
| saml | simplesamlphp | 8080 | [Expected Findings](expected_results_v4.md#profile-saml) | v4.2; note: port 8080 — avoid running alongside `identity` (Keycloak exposes 8080 internally) |
| kerberos | samba-dc | 88 (10088 on macOS), 389 | [Expected Findings](expected_results_v4.md#profile-kerberos) | v4.2; on macOS the system KDC holds `*:88`, so `lab.sh` publishes the KDC on host port 10088 (override with `KDC_HOST_PORT`); Linux keeps 88. `./lab.sh all` still skips this profile on macOS; set `LAB_INCLUDE_KERBEROS=1` to include it. Check a port with `netstat -an -p tcp \| grep -E '\.88 .*LISTEN'`. The scanner always probes port 88, so a host-side scan cannot reach a remapped KDC. Healthy means TCP 88 accepts a connection inside the container (the image has no smbclient). |
| database | postgres-ssl-off, mysql-ssl-off | 25432, 23306 | [Expected Findings](expected_results_v4.md#profile-database) | v4.3 (DAR) |
| storage-s3 | s3, s3-seed (run moto since Phase 220) | 29000 | [Expected Findings](expected_results_v4.md#profile-storage-s3) | v4.3 (DAR) |
| vault | vault-30 (1.17), vault-30-seed | 28200 | [Expected Findings](expected_results_v4.md#profile-vault) | v4.3 (DAR); independent of legacy `storage` profile |
| email | postfix-email, dovecot-email | 30025, 30465, 30587, 30143, 30993, 30110, 30995 (defaults; the seven `EMAIL_*_HOST_PORT` variables move them to `127.0.0.1:25`, `:465`, `:587`, `:143`, `:993`, `:110`, `:995`, the only ports a scan probes, see `./lab.sh help`) | [Expected Findings](expected_results_v4.md#profile-email) | v4.4 |
| broker | kafka-broker, rabbitmq-broker, redis-broker | 29092, 29093, 25672, 25671, 26379, 26380 | [Expected Findings](expected_results_v4.md#profile-broker) | v4.4; Kafka config mounted at `/mnt/shared/config/server.properties` (the `apache/kafka` image ignores `/etc/kafka/`), healthcheck probes 29092 (Phase 257 A-02). `redis-broker` installs its own `redis`-owned 0600 copy of the key, so it works whatever the host uid. `kafka-broker` and `rabbitmq-broker` read the host key directly as non-root users, so `lab.sh` keeps `labs/broker/certs/kafka.key` and `rabbitmq.key` at 0644 and corrects an older mode on every run |
| tls-cert-defects | tls-cert-expired, tls-cert-selfsigned, tls-cert-untrusted-ca, tls-cert-rsa1024 | 13444, 13445, 13446, 13447 | [Expected Findings](expected_results_v4.md#profile-tls-cert-defects) | v4.6 (Phase 46); single-profile target exercising TLS-FIND-01..05 cert-defect findings end-to-end |
| smime | smime-openldap, smime-seed | 38900 | [Expected Findings](expected_results_v4.md#profile-smime) | v4.10 (Phase 79); OpenLDAP seeded with alice/bob/carol userSMIMECertificate fixtures (RSA-1024/SHA-1, RSA-1024/SHA-256, RSA-2048/SHA-256). Plain LDAP only — LDAPS deferred per D-79-R9. Idempotent seed sidecar (`ldapadd -c`, swallows exit 68). |
| adcs | adcs-openldap, adcs-seed | 38910 | [Expected Findings](expected_results_v4.md#profile-adcs) | v4.10 (Phase 80); OpenLDAP seeded with msPKI schema + three certificate template fixtures (BadTemplate-ESC1, BadTemplate-ESC4, SafeTemplate) + a SHA-1-signed RSA-1024 fake CA (QuirkLabCA). Schema loaded via Bitnami `LDAP_CUSTOM_SCHEMA_DIR` (Plan 80-01 deviation; ldapadd cn=config + Dockerfile fallbacks committed but inactive). Plain LDAP only. Authenticated SIMPLE bind for real-AD parity; anonymous bind permitted in lab. Idempotent seed sidecar (`ldapadd -c`, swallows exit 68). Read-only enumeration only — no enrollment, no CSR, no writes (ADCS-09). |
| postgres-tls | postgres-tls | 39432 | [Expected Findings](expected_results_v4.md#profile-postgres-tls) | v5.0 Phase 89 (LAB-01); PostgreSQL with weak RSA key-exchange ciphers (AES128-SHA:AES256-SHA, TLS 1.2 only); QUIRK sees it only through the DB connector on 39432, which returns `PostgreSQL/plaintext-connections-allowed (1 non-SSL)` (HIGH, endpoint row). Reports healthy only when database `chaos` answers a query; a container left unhealthy by a half-initialised database is replaced by `./lab.sh down` and then `PROFILE_ARGS="--profile postgres-tls" ./lab.sh up`; no `reset` is needed, so the other lab volumes stay. |
| redis-tls | redis-tls | 39380, 39379 | [Expected Findings](expected_results_v4.md#profile-redis-tls) | v5.0 Phase 89 (LAB-02); Standalone Redis TLS with RSA key-exchange ciphers (AES128-SHA:AES256-SHA, TLS 1.2 only) on TLS port 39380; plaintext port 39379. broker_scanner.py Redis-TLS probe. The container installs its own `redis`-owned 0600 copy of the key, so native Linux works whatever the host uid. |
| kafka-tls | kafka-tls | 39093, 39092 | [Expected Findings](expected_results_v4.md#profile-kafka-tls) | v5.0 Phase 89 (LAB-04); Standalone Kafka (apache/kafka:3.9.0) with RSA key-exchange ciphers (TLS_RSA_WITH_AES_128/256_CBC_SHA, TLS 1.2 only) on TLS port 39093; plaintext listener 39092. broker_scanner.py Kafka probe. Phase 282 ORACLE-01: the config mounts at `/mnt/shared/config/server.properties` (the only path the image reads) and the healthcheck probes the TLS listener, so an ignored config goes unhealthy. `lab.sh` keeps the host key at 0644, so the image's non-root user can read it on native Linux. |
| grpc-tls | grpc-tls | 39443 | [Expected Findings](expected_results_v4.md#profile-grpc-tls) | v5.0 Phase 89 (LAB-05); Minimal Go gRPC server (grpc-go ALPN h2) with RSA-2048 self-signed cert. sslyze direct TLS probe on 39443; builds FROM golang:1.26-alpine (grpc-go v1.86.0, go 1.26.0) and negotiates the hybrid `X25519MLKEM768` group, so QUIRK also records `pqc-hybrid-detected` (`pqc_hybrid_endpoint_count = 1`). D-03 empirical gate PASSED — sslyze negotiates ALPN h2 endpoint successfully. |
| oqs-nginx | oqs-nginx | 39444 | [Expected Findings](expected_results_v4.md#profile-oqs-nginx) | v5.0 Phase 90 (PQC-01); digest-pinned openquantumsafe/nginx serving TLS 1.3 with X25519MLKEM768 hybrid key-exchange and ML-DSA-65 certificate. Agility ceiling anchor for D-04 before/after demo. Needs `--allow-internal-targets` for live scan (loopback bind). |
| fuzz-target | fuzz-target, fuzz-target-tls | 20100, 20143 | [Expected Findings](expected_results_v4.md#profile-fuzz-target) | v5.1 (Phase 96 LAB-01), Phase 282 (ORACLE-06); Deliberately-weak FastAPI REST service: no HSTS, http:// server URL in an OpenAPI spec that declares a bearer security scheme (spec-level `http_creds` MEDIUM; rebuild the image after upgrading with `up --build`), `/probe` returns 401 for bad tokens and accepts an RS256 token (from `GET /token`) or the HS256-with-public-key forgery (alg-confusion target), `/.well-known/jwks.json` exposes the RS256 public key. `fuzz-target-tls` (port 20143, nginx) fronts it with NULL-SHA256 and TLS 1.0/1.1 and its own certificate. The documented CLI run (`fqdns: ["localhost:20143", "localhost"]`, `--auth-bearer`, `REQUESTS_CA_BUNDLE`) gives `alg_confusion`, `cipher_weak`, `hsts_missing`, `tls_downgrade_accepted` and `http_creds`; without a token `alg_confusion` and `hsts_missing` vanish with no error. lab.sh ALL_PROFILES needs no edit — _derive_all_profiles discovers fuzz-target dynamically. |
| hwcompat | hwcompat-ssh, hwcompat-http, hwcompat-snmp | 20221, 20222 (`HWCOMPAT_HTTP_HOST_PORT`), 20223/udp | [Expected Findings](expected_results_hwcompat.md) | v5.7/v5.8 (Phase 127/133); Hardware fingerprinting validation — advisory-only, no score impact (D-01). hwcompat-ssh (port 20221): OpenSSH banner → vendor=Unknown (D-06: never suppressed). hwcompat-http (default host port 20222, which a scan never probes; set `HWCOMPAT_HTTP_HOST_PORT=127.0.0.1:80` and scan `ports_tls: [80, 20221]` with SNMP off to get the row, which lands on port 20221): nginx serving X-Device-Model: HPE-iLO5 header + iLO/5.0 Server → vendor=HPE, model=iLO5, confidence=high. hwcompat-snmp (port 20223 UDP, Phase 133): Net-SNMP (alpine:3.19 local build) serving Cisco IOS sysDescr OID → vendor=Cisco, fingerprint_method=snmp, confidence=medium. Scan with `quirk --config <file> --enable-snmp`; the community string comes from `connectors.snmp_community` (default `public`), and SNMP is probed on UDP 161 of each host that produced a TLS/SSH/PQC endpoint (see `docs/chaos-lab.md` §3.22). Phase 139 (SNMPV3-01..04) additionally serves a SNMPv3 USM user `quirkv3user` (SHA-auth + AES-priv) alongside the v2c `rocommunity`, enabling a live v3 auth+priv scan when `connectors.snmp_v3_credentials` is configured for `127.0.0.1`. Phase 261 adds a second USM user, `quirkv3authonly` (SHA-auth, no priv, passphrase `quirklabauthpass2`), which scans as `v3 authNoPriv` (amber badge on the dashboard). Requesting `quirkv3user` without priv is refused and reads `v3-failed-fell-back`. See `expected_results_hwcompat.md` for the v3 vs v2c-fallback expected findings. All images/bases pinned (CHAOS-05). lab.sh _derive_all_profiles() auto-discovers — no ALL_PROFILES edit needed. |
| otics | otics-modbus, otics-bacnet | 502, 47808/udp | [Expected Findings](expected_results_otics.md) | v5.10 (Phase 141, OTICS-04); OT/ICS fingerprinting validation — advisory-only, no score impact (D-01). D-09: standalone profile, not folded into `hwcompat` (OT/ICS is a distinct risk/protocol category). otics-modbus (port 502/TCP, local build `python:3.12-slim` + `pymodbus`): fragile Schneider Electric M221 PLC simulator answering FC 43/14 Read Device Identification → vendor=Schneider Electric, model=M221, firmware=1.6.2.0. otics-bacnet (port 47808/UDP, local build `python:3.12-slim` + `bacpypes3`): fragile Johnson Controls FX16 field controller simulator answering directed-unicast Who-Is/I-Am + ReadProperty(model-name, firmware-revision) → vendor=Johnson Controls (vendorID 5), model=FX16, firmware=9.0.1. Both simulators behaviorally enforce fragility (D-10): a second concurrent probe is reset/dropped and malformed input is reset/dropped, so the scanner's own D-05 one-strike circuit breaker / OTICS-03 single-in-flight guarantee — not a well-behaved responder — is what keeps them healthy. Scan with `--enable-modbus --enable-bacnet`. All images/bases pinned (CHAOS-05). lab.sh `_derive_all_profiles()` auto-discovers — no ALL_PROFILES edit needed. |
| segmented-network | segnet-gateway, segnet-live-tls, segnet-live-ssh, segnet-prober | none published (in-container access only) | [Expected Findings](expected_results_segmented_network.md) | v5.12 (Phase 152, DISC-09/DISC-10); realistic routed-segment unreachable-host lab for chunked discovery / partial-result tolerance and the DISC-10 nmap timing-engine empirical check. Two custom bridges — segnet-live (10.70.0.0/24, real reused TLS+SSH services) and segnet-dead (10.71.0.0/24, no containers) — joined by segnet-gateway (`alpine:3.20` + iptables), which REJECTs all FORWARD traffic to the dead subnet with `tcp-reset`/`icmp-host-unreachable` instead of silence. **Published Ports diverges from every other row (none)** — macOS Docker Desktop cannot route host traffic into custom bridges, so all scans run via `docker compose -p chaoslab --profile segmented-network exec segnet-prober nmap ...` from segnet-prober (`sensor.Dockerfile`, joined to segnet-live only + explicit route to segnet-dead via the gateway — see chaos-lab.md §3.24 for why prober cannot join segnet-dead directly). Dead-range verification target: 10.71.0.0/26 (62 usable addrs); the gateway's own 10.71.0.2 is excluded from the automated REJECT-rule sweep (a probe to .2 hits the gateway's own INPUT chain, not the FORWARD-chain REJECT rule under test), leaving 61 addresses genuinely REJECT-verified via `compare_discovery.py` — a raw nmap sweep of the full /26 (64 addresses) independently confirmed 63/64 REJECT-rule hits with .2 correctly excluded as gateway-self. A scaled reproduction of the original ~1024-host batch, not a 1:1 replica; the REJECT rule covers the whole /24 so no per-dead-host container is needed. lab.sh `_derive_all_profiles()` auto-discovers — no ALL_PROFILES edit needed. |
| multihost | mh-edge-legacy, mh-edge-expired, mh-app-crownjewel, mh-db-finance, mh-cache-session, mh-identity-dc, mh-saml-idp, mh-storage-archive, mh-storage-seed, mh-pki-ca, mh-ssh-jump, mh-edge-rsa1024, mh-edge-sha1, mh-edge-chainbroken, mh-legacy-intranet, mh-intranet-wiki, mh-intranet-tickets, mh-intranet-jenkins, mh-intranet-fileshare, mh-intranet-printsrv, mh-intranet-monitoring, mh-vpn-gateway, mh-mail-relay, mh-vendor-portal, mh-backup-console, mh-devtest-api, mh-staging-web, mh-iot-controller, mh-erp-frontend, mh-hr-portal, mh-payroll, mh-db-hr, mh-prober (33 services: 31 target hosts + mh-storage-seed + mh-prober) | none published (in-container access only) | [Expected Findings](expected_results_v4.md#profile-multihost) | 999.110 (2026-09-13; estate grown to 31 targets by 2026-09-14); THIRTY-ONE INDEPENDENT HOSTS on a third custom bridge `labnet` (10.80.0.0/24), each carrying a different crypto posture chosen to span the scanner's finding domains: TLS-weak (.10), expired-cert (.11), modern-TLS **crown jewel** (.20), Postgres at-rest (.30), Redis broker (.31), LDAP identity (.40), SAML identity (.41), S3 at-rest with one UNENCRYPTED bucket (.50), step-ca PKI (.60), SSH (.70), plus mh-prober (.200). **Additive by construction** — re-homes nothing, and no other profile's ports, services or oracle expectations change. This is the demonstrable slice of 999.110, NOT the full item: the full shape re-homes all 90 services onto logical hosts and rewrites every `expected_results_*.md` per-host, which is effort M. **Published Ports is `none` on purpose** (same as segmented-network) — `expose:` only, so the 31 hosts cannot collapse back onto 127.0.0.1 and cannot collide with the ~60 host ports the other profiles claim; macOS Docker Desktop cannot route into custom bridges, so scans run from mh-prober. Generalises the segmented-network static-`ipv4_address` precedent. **Live run 2026-09-14 (scoring v3): 400 findings, 5 CRITICAL / 14 HIGH / 33 MEDIUM / 16 LOW / 332 INFO across 37 hosts (31 subnet targets + 6 connector pseudo-hosts), readiness 15/100 POOR** (computed 61, capped by 5 open CRITICALs); **28 of 31 hosts carry actionable findings** — Postgres/LDAP/SSH return INFO only, recorded as an honest limitation in the oracle rather than papered over. The estate has grown past the original thin slice to **31 targets**; the oracle's per-host table covers all of them from measured output as of 2026-09-14. NOTE: `lab.sh up` does not pass `--build`, so a stale `chaoslab-mh-prober` image silently reproduces the superseded v2 score of 91/100 — rebuild with `docker compose -p chaoslab --profile multihost build mh-prober` before quoting any score. Scan: `docker exec chaoslab-mh-prober-1 quirk --config /scan-config.yaml --allow-internal-targets --allow-cleartext-broker-probe`. mh-kdc reports healthy when TCP 88 accepts a connection inside the container; the image has no smbclient. lab.sh `_derive_all_profiles()` auto-discovers — no ALL_PROFILES edit needed. |

## Distributed Topology

The distributed topology (`docker-compose.distributed.yml`) validates the v5.4 multi-segment
distributed sensor architecture (MERGE-03). It is NOT a named profile in `docker-compose.yml`
and does NOT appear in `ALL_PROFILES` — it is a structurally separate compose file with its
own `lab.sh distributed` command arm.

### Network Layout

Three distinct bridge networks are used. Docker enforces that no two user-defined bridge
networks may share a subnet on a single daemon, so each segment uses a distinct CIDR:

| Network | Subnet | Purpose |
|---------|--------|---------|
| `segment-a` | `10.10.0.0/24` | Segment A — `tls-target-a` + `sensor-a` |
| `segment-b` | `10.20.0.0/24` | Segment B — `tls-target-b` + `tls-weak-b` + `sensor-b` |
| `console-net` | `10.30.0.0/24` | Console management — `console` + sensor push paths |

Each TLS target carries the DNS alias `crypto.internal` on **its own segment network only**.
Docker per-network embedded DNS means `sensor-a` (on segment-a) resolves `crypto.internal`
to `tls-target-a`, and `sensor-b` (on segment-b) resolves it to `tls-target-b` — neither
sensor can reach the other segment's target. Both sensors scan `crypto.internal:443` and
record `host="crypto.internal"` verbatim (`tls_scanner.py:188-189`, `:351-352`), producing
two distinct `CryptoEndpoint` rows in the merged CBOM differing only by `sensor_id`.

**v5.5 LAB-01 addition:** `segment-b` gains a second target, `tls-weak-b` (`10.20.0.20`),
running nginx:1.28.0 with `nginx/legacy/nginx.conf` (TLS 1.0/1.1 + HIGH:MEDIUM ciphers).
sensor-b mounts `sensor-config-b.yaml` which includes `10.20.0.20` in `include_ips`, so
sensor-b scans both the modern (`crypto.internal:443`) and weak-TLS (`10.20.0.20:443`)
targets. sensor-a cannot reach `10.20.0.20` — segment isolation is preserved. This enables
the Phase 111 per-segment score/filter to be exercised end-to-end (Test 7 in `distributed-e2e.sh`).

### Commands

```bash
# Build images and start all distributed services
./lab.sh distributed up

# Run enroll→push→merge end-to-end orchestration
# (enrolls with --allow-internal-console --allow-insecure-console: the lab console is
# plain HTTP on the isolated console-net docker network)
./lab.sh distributed e2e

# Stop and remove distributed containers
./lab.sh distributed down

# Show running distributed container status
./lab.sh distributed status

# Tail logs for a specific service
./lab.sh distributed logs console
./lab.sh distributed logs sensor-a
./lab.sh distributed logs sensor-b
```

### Expected Findings

See the full oracle (service table, E2E outcome, MERGE-03 rationale):
[Expected Findings — Distributed Topology](expected_results_distributed.md#topology-distributed)

The `ALL_PROFILES` sweep in `lab.sh all` is unaffected — it covers only `docker-compose.yml`.

---

### Image Pin Policy

All services in `docker-compose.yml` carry an explicit version tag because floating tags (`:latest`, `:8`, `:3`) are silently advanced by Docker Hub, which is exactly what broke four services at once and was discovered under Phase 999.83 / BACK-90.

- Major-only tags (e.g. `mysql:8`, `nginx:1`, `postgres:15`) are NOT acceptable — Docker Hub re-points them across breaking minor releases.
- Minor or dated pins ARE acceptable — e.g. `mysql:8.0`, `gitea/gitea:1.21`, `hashicorp/vault:1.17`, `minio/minio:RELEASE.YYYY-MM-DDTHH-MM-SSZ`.
- When upgrading a pin, treat it as a chaos-lab maintenance change per CLAUDE.md: update `lab.sh` / `README.md` / `expected_results_v4.md` together in the same commit if behavior changes.

Pins enforced this phase: `gitea/gitea:1.21` (unchanged), `minio/minio:RELEASE.2025-09-07T16-13-09Z` (newly pinned from `:latest`), `mysql:8.0` (newly pinned from `:8`), and legacy `hashicorp/vault:1.15` deleted along with the deprecated `storage` profile.

**Phase 82-01 image-pin sweep (2026-05-16, CHAOS-05):** Every remaining floating tag or bare image reference promoted to a specific minor/patch version. Notable changes: `nginx:stable → 1.28.0`, `httpd:2.4 → 2.4.63`, `postgres:16 → 16.6`, `postgres:15 → 15.10`, `mysql:8.0 → 8.0.40`, `redis:7-alpine → 7.4.1-alpine`, `rabbitmq:3-management → 3.13.7-management`, `haproxy:latest → 3.0.5`, `localstack/localstack:3 → 3.8.1`, `azurite → 3.33.0`, `step-ca → 0.28.1`, `registry:2 → 2.8.3`, `docker:24-dind → 24.0.9-dind`, `gitea/gitea:1.21 → 1.21.11`, `alpine → 3.20`, `simplesamlphp → 1.19.7`, `minio/mc:latest → RELEASE.2024-11-21T17-21-54Z`, `lscr.io/linuxserver/openssh-server → 9.9_p2-r0-ls180`. The identity-profile `osixia/openldap:1.5.0` and `osixia/phpldapadmin:0.9.0` pins were left as-is — both upstreams are unmaintained, and migration is out of scope for v4.10. CI gate (no `:latest`, no bare images) lands in Plan 82-04.

**Phase 220: MinIO replaced by moto (2026-10-01):** The `minio`, `minio-seed`, `mh-storage-archive`, and `mh-storage-seed` services now run `motoserver/moto:5.2.3` (Apache-2.0, Docker Hub, amd64+arm64), not MinIO. MinIO's images became unpullable from every channel: Docker Hub withdrew them (404, 2026-09-13), quay.io refused anonymous pulls (401, measured 2026-09-30), and dl.min.io returns 410 for both pinned releases. A planned GHCR mirror of the operator's cached copies died when that cache was lost on 2026-10-01. Rather than build and redistribute AGPLv3 MinIO from source, the operator replaced it with moto. The scanner needs only `list_buckets`, `get_bucket_encryption` and the `ServerSideEncryptionConfigurationNotFoundError` for an unencrypted bucket, and all three were verified live against moto. Endpoints are unchanged (`:29000` for storage-s3, `10.80.0.50:9000` for multihost, via `MOTO_PORT=9000`). MinIO's `:9001` console is gone, so storage-s3 no longer publishes 29001 and multihost `.50` drops from 2 plaintext-HTTP HIGHs to 1. Seeding is `storage/s3-seed.py` (boto3, run from the same moto image), replacing the two `mc` shell scripts. The service names, the `minio` hostname and the `minioadmin` credentials were kept as historical names until Phase 282 (Renamed 2026-12: the `storage-s3` services are now `s3` and `s3-seed`, the credentials `labaccess` / `labsecret`). `test_profile_re_up_is_idempotent` still skips honestly only when a `docker compose up` failure is a registry pull refusal naming the exact refused image AND an anonymous control probe against a known-public repo on that same registry still returns HTTP 200. See `tests/chaos_registry_probe.py` and Phase 220 D-04. A generic failure, or a refusal whose control probe also fails, still fails the test.

**Renamed 2026-12: services `minio` and `minio-seed` are now `s3` and `s3-seed`, and the credentials `minioadmin` / `minioadmin` are now `labaccess` / `labsecret` (Phase 282).** Run `./lab.sh down` before you update, or remove the old `*-minio-1` containers by name, because compose no longer owns them after the rename.

## Documentation

- **Full operator guide:** [`docs/chaos-lab.md`](../docs/chaos-lab.md)
- **Expected scanner findings (UAT oracle):** [`expected_results_v4.md`](./expected_results_v4.md)
- **Historical reference:** [`CHAOS_LAB_BUILD_AND_OPERATIONS_text_only.md`](./CHAOS_LAB_BUILD_AND_OPERATIONS_text_only.md)
- **Ad-hoc scan client configs:** [`scan-configs/`](./scan-configs/README.md)

## Phase C (mTLS + step-ca)

Generate and rotate short-lived certs, and restart the Phase C gateway automatically:

```bash
chmod +x scripts/phaseC_stepca_issue.sh
./scripts/phaseC_stepca_issue.sh
# loop:
./scripts/phaseC_stepca_issue.sh --loop --every-min 5
```

## Historical Reference

> **Historical artifact:** `CHAOS_LAB_BUILD_AND_OPERATIONS_text_only.md` in this directory is retained for reference but is no longer updated. The `docs/chaos-lab.md` guide is the authoritative reference.
