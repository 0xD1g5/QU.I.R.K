# Expected Scanner Results — v4 Oracle

**Scope:** Every Docker Compose profile shipped through QU.I.R.K. v4.4 (v4.0 baseline + v4.1/4.2 expansions + v4.3 DAR + v4.4 messaging).
**Status:** Authoritative. Supersedes `expected_results_v3.md`.
**Schema:** Per-profile H2 sections (`## Profile: <name>`). Network-listener profiles use `Port | Service | Expected protocol | Expected condition / tag | Notes`. DAR / config-introspection profiles use category-tuned schemas (see plan 40-03 for database / storage-s3 / vault / storage / email / broker).

Use the matching `## Profile: <name>` anchor as the cross-reference target from `README.md` (D-11).

Host assumed: `127.0.0.1`

---

## Profile: core

*The "core" baseline — always-on TLS / HTTP / SSH chaos matrix; present in every `./lab.sh up` regardless of profile selection.*

These services have **no profile tag** in `docker-compose.yml` — Compose brings them up automatically with every `up` invocation regardless of `--profile` flags. No `PROFILE_ARGS` needed; start with:

```bash
./lab.sh up
```

> **Host address (2026-12-24):** `tls-modern` publishes 443 on `${TLS_MODERN_HOST_BIND:-0.0.0.0}`. Expected findings below are unchanged either way when scanning 127.0.0.1; with `TLS_MODERN_HOST_BIND=127.0.0.1`, a scan of the lab host's LAN address will not see port 443.

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 443 | tls-modern | TLS | MODERN_TLS | TLS 1.3 typically negotiates. `MODERN_TLS` is a lab label. Measured 2026-12-30 (127.0.0.1, `scan.ports_tls: [443]`): TLSv1.3, `TLS certificate issued by untrusted CA` (MEDIUM), `TLS certificate uses quantum-vulnerable RSA key` (MEDIUM), and no `Legacy TLS cipher suites accepted` finding. The service mounts `nginx/core-modern/nginx.conf` (ECDHE with GCM or ChaCha20 only), so AES128-SHA is refused and ECDHE-RSA-AES256-GCM-SHA384 is accepted |
| 8443 | tls-legacy | TLS | LEGACY_TLS | May negotiate TLS 1.2 on modern OpenSSL |
| 9443 | tls-expired | TLS | CERT_EXPIRED_OR_EXPIRING | Cert validity failure/near-expiry datapoint |
| 10443 | tls-selfsigned | TLS | CERT_SELFSIGNED | Untrusted/self-signed datapoint |
| 11443 | tls-mtls-required | TLS | MTLS_REQUIRED | Detected after a completed TLS handshake (a TLS 1.3 certificate-required alert, or the HTTP 400 "No required SSL certificate was sent" reply to a post-handshake probe); stored as `tls_blocker_reason` MTLS_REQUIRED with no `scan_error`; INFO "mTLS required" on the dashboard and in the report; certificate fields kept (Phase 238) |
| 12443 | tls-slow-proxy | TLS | TLS_SLOW_PROXY | Useful for timeout/concurrency testing |
| 8444 | http-on-8444 | HTTP | HTTP_ON_TLS_LIKE_PORT | Wrong protocol on "TLS-like" port |
| 8000 | legacy-http | HTTP | PLAINTEXT_HTTP | Hygiene datapoint |
| 2222 | ssh-alt | SSH | SSH_BANNER | Non-standard SSH port |
| 5555 | unknown-port | UNKNOWN | UNKNOWN_OPEN_PORT | Open port with ambiguous protocol |

---

## Profile: phaseA

*Service-inventory expansion + TLS chain scenarios + SNI ingress.*

```bash
PROFILE_ARGS="--profile phaseA" ./lab.sh up
```

### Phase A1 — Service Inventory Expansion

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 15001 | tls-altport | TLS | TLS_ON_ODD_PORT | TLS listener on non-standard port |
| 18000 | http-redirect | HTTP | HTTP_REDIRECT_302 | Should return 302 Location header |
| 5556 | unknown-port-2 | UNKNOWN | UNKNOWN_OPEN_PORT_2 | Second unknown service |
| 15432 | postgres-plain | UNKNOWN (non-HTTP) | DB_PLAINTEXT_POSTGRES | TCP service, not HTTP/TLS by default |
| 16379 | redis-plain | REDIS-PLAIN (fingerprint PING reply) | DB_PLAINTEXT_REDIS; risk: "Plaintext Redis listener (no auth)" (HIGH) when 16379 is in the scanned port set | No TLS handshake blocked assessment (Phase 265 D-14) |
| 15672 | rabbitmq-mgmt | HTTP | RABBITMQ_MGMT_HTTP | HTTP UI (proxy target for ingress) |

**Notes**
- For Postgres the classifier may label as `UNKNOWN` unless you implement protocol-specific probing. That's fine — it's a datapoint for "non-HTTP services in inventory."
- Since Phase 265 (D-14) the fingerprint stage sends one Redis `PING` to a non-TLS, non-HTTP port. A `+PONG`, `-NOAUTH` or `-DENIED` reply makes the port one `REDIS-PLAIN` row with HIGH "Plaintext Redis listener (no auth)", so 16379 is no longer `UNKNOWN` or a TLS candidate. Covered by `tests/test_redis_fingerprint_265.py::test_fingerprint_silent_redis_is_redis` and `tests/test_redis_plain_row_265.py::test_report_surface_plaintext_redis_high_no_handshake_blocked`.

### Phase A2 — TLS Chain Scenarios

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 13443 | tls-missing-intermediate | TLS | CERT_CHAIN_INCOMPLETE | Leaf presented without required intermediate |
| 14443 | tls-rsa1024 | TLS | CERT_RSA_1024 | Weak RSA key size |
| 15443 | tls-sha1 | TLS | CERT_SHA1_SIG | SHA1-signed cert (legacy). Phase 238 (DETECT-07): emits HIGH `TLS certificate uses a weak signature hash` (CA-issued leaf) on both the report and the dashboard |

**Notes**
- Some clients may treat SHA1 as unacceptable; this is intended for detection.

### Phase A3 — Ingress / SNI (multi-vhost behind single TLS port)

Ingress listener:
- `24443` → TLS terminator with **SNI routing** (multiple hostnames on one port)

| Port | Hostname (SNI) | Expected protocol | Backend | Expected tag |
|---:|---|---|---|---|
| 24443 | app1.chaos.local | TLS | whoami | INGRESS_SNI_APP1 |
| 24443 | app2.chaos.local | TLS | whoami | INGRESS_SNI_APP2 |
| 24443 | legacy.chaos.local | TLS | legacy-http (8000) | INGRESS_SNI_LEGACY |
| 24443 | rabbitmq.chaos.local | TLS | rabbitmq-mgmt (15672) | INGRESS_SNI_RABBITMQ |

**Validation commands**
- `curl -k --resolve app1.chaos.local:24443:127.0.0.1 https://app1.chaos.local:24443/`
- `curl -k --resolve app2.chaos.local:24443:127.0.0.1 https://app2.chaos.local:24443/`
- `curl -k --resolve legacy.chaos.local:24443:127.0.0.1 https://legacy.chaos.local:24443/ | head`
- `curl -k --resolve rabbitmq.chaos.local:24443:127.0.0.1 https://rabbitmq.chaos.local:24443/ | head`

---

## Profile: cloud

*LocalStack S3/STS/IAM + Azurite (Blob/Queue/Table) behind TLS terminators on 21000-21002 and 24566.*

```bash
PROFILE_ARGS="--profile cloud" ./lab.sh up
```

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 24566 | localstack-tls | TLS | CLOUD_AWS_LOCALSTACK_TLS | LocalStack gateway behind TLS; SNI hostname: aws.chaos.local |
| 21000 | azurite-blob-tls | TLS | CLOUD_AZURITE_BLOB_TLS | Azurite Blob behind TLS; SNI hostname: blob.chaos.local |
| 21001 | azurite-queue-tls | TLS | CLOUD_AZURITE_QUEUE_TLS | Azurite Queue behind TLS; SNI hostname: queue.chaos.local |
| 21002 | azurite-table-tls | TLS | CLOUD_AZURITE_TABLE_TLS | Azurite Table behind TLS; SNI hostname: table.chaos.local |

**Validation commands**
- `curl -k --resolve aws.chaos.local:24566:127.0.0.1 https://aws.chaos.local:24566/__tls_ok`
- `curl -k --resolve aws.chaos.local:24566:127.0.0.1 https://aws.chaos.local:24566/_localstack/health`
- `curl -k --resolve blob.chaos.local:21000:127.0.0.1 https://blob.chaos.local:21000/__tls_ok`
- `curl -k --resolve queue.chaos.local:21001:127.0.0.1 https://queue.chaos.local:21001/__tls_ok`
- `curl -k --resolve table.chaos.local:21002:127.0.0.1 https://table.chaos.local:21002/__tls_ok`

---

## Profile: identity

*Keycloak IdP + step-ca + OpenLDAP + mTLS gateway.*

```bash
PROFILE_ARGS="--profile identity" ./lab.sh up
```

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 15449 | keycloak-tls | TLS | IDP_TLS | Keycloak behind TLS proxy; cert subject CN=keycloak.chaos.local |
| 19000 | step-ca | TLS | PRIVATE_CA_TLS | CA health endpoint should be reachable |
| 13890 | openldap | UNKNOWN (non-HTTP) | LDAP_TCP | LDAP service (plaintext unless LDAPS added) |
| 18082 | phpldapadmin | HTTP | LDAP_ADMIN_HTTP | HTTP UI |
| 16443 | mtls-gateway | TLS | MTLS_REQUIRED | Should fail without client cert; succeeds with issued cert later |

**Notes**
- LDAP will likely show as `UNKNOWN` unless you add LDAP probing later (fine for now).
- mTLS gateway should be treated as TLS-associated even if handshake is blocked.

---

## Profile: pki

*mTLS gateway on a placeholder step-ca certificate set. The `pki` profile starts `whoami` itself and needs no other profile.*

```bash
PROFILE_ARGS="--profile pki" ./lab.sh up
```

> **Dependency:** The gateway depends only on `whoami` (included in the `pki` profile). It never calls step-ca at runtime; it serves the generated placeholder certs under `certs/stepca`.

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|---:|---|---|---|---|
| 17443 | mtls-stepca-gateway | TLS 1.2/1.3 | MTLS_STEPCA | mTLS gateway; proxies to whoami (started by the pki profile). Measured 2026-12-30 by an IP-target scan of `127.0.0.1` with `scan.ports_tls: [17443]`, fresh checkout and again after the profile's `down -v` (the default placeholder set): TLSv1.3, `mTLS required` (INFO, `tls_blocker_reason=MTLS_REQUIRED`), `TLS certificate issued by untrusted CA` (MEDIUM), `TLS certificate uses quantum-vulnerable ECDSA key` (MEDIUM). A client with no certificate gets `400 No required SSL certificate was sent`, never the `whoami` body. |
| 17443 | mtls-stepca-gateway (after `./scripts/phaseC_stepca_issue.sh`) | TLS 1.2/1.3 | MTLS_STEPCA | Same scan with the 24-hour certs issued from a running step-ca (also unchanged after `down -v`): `mTLS required` (INFO), `TLS certificate expiring within 30 days` (MEDIUM), `TLS certificate issued by untrusted CA` (MEDIUM), `TLS certificate uses quantum-vulnerable RSA key` (MEDIUM), `Legacy TLS cipher suites accepted` (LOW). Once the leaf expires, `./lab.sh certs` replaces the set with the placeholder set, but a running gateway keeps serving the expired leaf until it is recreated: `docker compose -p chaoslab --profile pki up -d --force-recreate mtls-stepca-gateway` (`lab.sh` prints this command when it replaces a set). |

> **Why an IP scan reaches the server (2026-12-30):** the scanner sends no SNI for an IP target, so the earlier default server with `ssl_reject_handshake on` rejected every handshake and the scan returned only an INFO finding. That server is removed; the one remaining server has `ssl_verify_client on`. The four cloud gateways (localstack-tls and the three azurite gateways) still carry the reject server; they are out of scope for this change.

---

## Profile: jwt

*4 JWT microservices with weak alg configs (LAB-01 / SCAN-03).*

```bash
PROFILE_ARGS="--profile jwt" ./lab.sh up
```

| Port | Service | Algorithm | Expected Finding | Key Size | Notes |
|-----:|---------|-----------|-----------------|----------|-------|
| 20001 | jwt-rs256 | RS256 (RSA) | no finding; inventoried in the CBOM (healthy-key finding deferred, ledger 261116-healthy-quantum-vulnerable-jwks-key-finding) | 2048-bit | RS256 at 2048 bits is classically safe; the key is quantum-vulnerable and shows in the CBOM, not as a finding (Phase 238 D-33) |
| 20002 | jwt-hs256 | HS256 (HMAC-SHA256) | CRITICAL "JWKS publishes secret key material" | 128-bit | The lab publishes the HMAC key's `k` member in its JWKS, so the key-material rule fires before the HMAC rule (Phase 238 D-02 rule 2) |
| 20003 | jwt-rsa1024 | RS256 (RSA) | HIGH "JWKS key uses undersized RSA key" | 1024-bit | RSA-1024 is below the 2048-bit minimum (Phase 238 D-02 rule 4) |
| 20004 | jwt-algnone | none | CRITICAL "JWKS key declares alg:none" | none recorded (empty `k`; stored key size is NULL, measured 2026-11-17) | The key declares alg none; its `k` member is empty, and rule 1 wins first in any case (Phase 238 D-02 rule 1) |

**Scanner validation command:** the JWT scanner reads its targets from `connectors.jwt_targets`,
not from `--targets-file` (see `docs/chaos-lab.md` section 3.6). Put this fragment in the config
file you scan with:

```yaml
connectors:
  enable_jwt: true
  jwt_targets:
    - "http://localhost:20001"
    - "http://localhost:20002"
    - "http://localhost:20003"
    - "http://localhost:20004"

security:
  allow_internal_targets: true
```

```
quirk --config config.yaml
```
**Expected:** exactly three JWKS findings, the same on the dashboard and in the report, with
the titles in the table above: 2 CRITICAL (20002 and 20004) and 1 HIGH (20003). 20001 produces
no finding.

---

## Profile: registry

*Docker Registry v2 + 3 seeded images with old crypto libs.*

```bash
PROFILE_ARGS="--profile registry" ./lab.sh up
```

| Image | Package | Version | Expected Finding | Notes |
|-------|---------|---------|-----------------|-------|
| image-old-libssl | openssl | 1.0.2n (ubuntu:18.04) | OUTDATED_CRYPTO_LIB | Syft detects openssl in allowlist |
| image-old-libssl | libssl1.0.0 | 1.0.2n | OUTDATED_CRYPTO_LIB | Additional libssl package |
| image-old-pycrypto | cryptography | 2.9.2 | OUTDATED_CRYPTO_LIB | Syft detects Python cryptography package |
| image-old-pycrypto | pyopenssl | 19.1.0 | OUTDATED_CRYPTO_LIB | Syft detects pyOpenSSL package |
| image-mixed | openssl | 1.0.2n | OUTDATED_CRYPTO_LIB | Combined old libssl + old pycrypto |
| image-mixed | cryptography | 2.9.2 | OUTDATED_CRYPTO_LIB | Combined finding |

**Scanner validation command:** container scanning is config-driven — there is no
`--container` flag. Set `connectors.enable_container: true` and
`connectors.container_targets` in `config.yaml` (a fragment, not a whole config):
```yaml
connectors:
  enable_container: true
  container_targets:
    - localhost:20005/image-old-pycrypto
    - localhost:20005/image-old-libssl
    - localhost:20005/image-mixed
```
```
quirk --config config.yaml
```
**Expected:** Container scanner returns at least 4 crypto library findings (cryptography, pyopenssl, openssl per image).

**Dashboard (Phase 236):** the same container crypto-library findings now also appear on the dashboard Findings page (one row per package, titles and severities identical to the report, protocol `CONTAINER`), so an end-of-life OpenSSL 1.0.x image lowers the dashboard score exactly as it lowers the report score. Per-package counts for a live registry run are not re-measured here.

---

## Profile: source

*Gitea + seeded repos with crypto anti-patterns (semgrep target; scanned with QU.I.R.K.'s bundled crypto ruleset).*

> **Idempotency contract (CHAOS-03 / DEF-999.83-C, 2026-05-16):** The
> `gitea-seed` sidecar is idempotent — re-running `PROFILE_ARGS="--profile source"
> ./lab.sh up` against a persisted `gitea_data` volume is a no-op. A
> sentinel-repo existence probe at the top of `source/seed.sh` checks
> `/api/v1/repos/labadmin/crypto-antipatterns-python`; if present, the script
> logs `[seed] sentinel repo crypto-antipatterns-python already present;
> skipping seed` and exits 0 immediately, avoiding the prior HTTP 409
> duplicate-repo cascade. The per-repo `repo_exists` checks remain as a
> defense-in-depth layer for partial-seed states. Verified live on macOS
> Docker Desktop: two consecutive `up` cycles produced `chaoslab-gitea-seed-1
> Exited (0)` with the skip message and zero 409s. Scanner findings against
> the seeded repos unchanged.

```bash
PROFILE_ARGS="--profile source" ./lab.sh up
```

| Repo | File | Anti-Pattern Category | Bundled rule ids expected | Notes |
|------|------|-----------------------|---------------------------|-------|
| crypto-antipatterns-python | crypto/weak_algorithms.py | Weak algorithm (MD5/SHA-1/DES/RC4/ECB) | quirk.python.weak-hash.md5, quirk.python.weak-hash.sha1, quirk.python.weak-cipher.des, quirk.python.weak-cipher.rc4, quirk.python.ecb-mode | MD5, SHA-1, DES, RC4, ECB mode |
| crypto-antipatterns-python | secrets/hardcoded_keys.py | Hardcoded keys/secrets | quirk.python.hardcoded-key | RSA key + AES key + API secret literal |
| crypto-antipatterns-python | crypto/weak_random.py | Weak random / custom crypto | quirk.python.insecure-random, quirk.python.weak-hash.md5 | random.random() for security |
| crypto-antipatterns-python | crypto/deprecated_protocols.py | Deprecated protocol usage | quirk.python.legacy-tls, quirk.python.weak-hash.md5 | TLS 1.0 pinning |
| crypto-antipatterns-go | main.go | Weak algorithm (MD5/SHA-1/DES/RC4/ECB) | quirk.go.weak-hash.md5, quirk.go.weak-hash.sha1, quirk.go.weak-cipher.des, quirk.go.weak-cipher.rc4, quirk.go.insecure-random, quirk.go.ecb-mode | crypto/md5, crypto/des, crypto/rc4, math/rand |
| crypto-antipatterns-java | src/CryptoAntiPatterns.java | Weak algorithm + hardcoded | quirk.java.weak-hash.md5, quirk.java.weak-cipher.des, quirk.java.ecb-mode, quirk.java.insecure-random, quirk.java.hardcoded-key | MessageDigest MD5, DES cipher, hardcoded key |

**Manual validation (offline, bundled ruleset):** clone a seeded repo, then scan it with QU.I.R.K. using the clone's directory in `source_targets` (a URL is refused; clone first). Or run semgrep directly against the installed rules directory:
```
git clone http://localhost:20006/labadmin/crypto-antipatterns-python && semgrep --metrics=off --disable-version-check --config <site-packages>/quirk/scanner/rules/crypto crypto-antipatterns-python
```
**Expected:** a QU.I.R.K. scan with `enable_source` and the three clones in `source_targets` records one SOURCE row per match, with the bundled rule id as the cipher suite and `file:line` as the location. Each seeded file yields at least the rule ids in the table above, and the CBOM gains MD5, SHA-1, DES and RC4 algorithm components. The scan runs offline with semgrep's metrics off. A URL listed in `source_targets` is refused with "URLs are not supported; clone the repository and list the local directory in source_targets".

**Semgrep not installed (5.28.1):** a scan with `enable_source` and these clones in `source_targets` records the `source_scanner` phase as `skipped: missing-binary` (Scan Coverage reads `Not assessed`), emits one ADVISORY `missing_binary` row counted as a scan error, prints `QRK-INSTALL-008` on stderr, and produces zero SOURCE findings.

---

## Profile: ssh-weak

*OpenSSH 7.6p1 with deliberately weak KEX/hostkey/MAC algorithms on port 20022.*

```bash
PROFILE_ARGS="--profile ssh-weak" ./lab.sh up
```

| Port | Service | Algorithm Class | Expected ssh-audit Finding | Severity |
|-----:|---------|----------------|---------------------------|----------|
| 20022 | ssh-weak | KEX | diffie-hellman-group1-sha1 | CRITICAL |
| 20022 | ssh-weak | KEX | diffie-hellman-group14-sha1 | WARNING |
| 20022 | ssh-weak | KEX | diffie-hellman-group-exchange-sha1 | WARNING |
| 20022 | ssh-weak | HostKey | ssh-dss | CRITICAL |
| 20022 | ssh-weak | MAC | hmac-md5 | CRITICAL |
| 20022 | ssh-weak | MAC | hmac-sha1 | WARNING |

**Scanner validation command:**
```
docker compose --profile ssh-weak up -d && sleep 5 && ssh-audit localhost:20022
```
**Expected:** ssh-audit returns >= 3 critical/warning findings for KEX (group1-sha1), hostkey (ssh-dss), and MAC (hmac-md5).

---

## Profile: ldaps

> **Note:** As of 2026-05-15 the `ldaps` service runs on `bitnamilegacy/openldap:2.6.10-debian-12-r4` (was `osixia/openldap:1.5.0`) for macOS Docker Desktop bind-mount compatibility (BACK-91 / DEF-999.83-A). The osixia entrypoint chowns bind-mounted cert files at startup, which fails on macOS where bind-mounts are read-only; bitnami's entrypoint does not. The `bitnamilegacy/*` namespace hosts the post-2025 free images that used to live under `bitnami/*` before Bitnami migrated to paid Secure Images. TLS cert set and crypto findings are unchanged — verified against the same `./certs/modern.{crt,key}` material and CA.
>
> **Phase 82-01 live verification (2026-05-16):** `./lab.sh down && PROFILE_ARGS="--profile ldaps" ./lab.sh up` round-tripped cleanly on macOS Docker Desktop across two consecutive cycles. `LDAPTLS_REQCERT=never ldapsearch -x -H ldaps://localhost:636 -b 'dc=chaos,dc=local' -LLL -s base` returned the base DN (`dn: dc=chaos,dc=local`, `objectClass: dcObject`, `o: example`) on both cycles with no chown errors and no slapd init failures. DEF-999.83-A is closed.

*OpenLDAP over LDAPS on standard port 636 with self-signed cert.*

```bash
PROFILE_ARGS="--profile ldaps" ./lab.sh up
```

| Port | Service | Expected TLS Finding | Notes |
|-----:|---------|---------------------|-------|
| 636 | ldaps | TLS certificate chain | sslyze returns cert chain for modern.crt (self-signed lab cert) |
| 636 | ldaps | CERT_SELFSIGNED | modern.crt is self-signed lab cert — sslyze detects untrusted issuer |
| 636 | ldaps | Protocol support | TLS 1.2/1.3 depending on OpenLDAP version |

**Scanner validation command:**
```
docker compose --profile ldaps up -d && sleep 5 && sslyze --targets localhost:636
```
**Expected:** sslyze returns TLS certificate chain findings including self-signed cert detection.

## Profile: ldaps — Code-Signing Fixture

*Added Phase 95 LAB-01 (CSIGN-01): the `ldaps` service now also carries a user with a
`userCertificate` attribute containing a cert with CodeSigning EKU (OID 1.3.6.1.5.5.7.3.3)
and a weak RSA-1024 / SHA-1 signature — exercises the code-signing scanner HIGH path.*

*The `ldaps-codesign-seed` sidecar seeds `uid=codesign-weak` into `dc=chaos,dc=local` via
an idempotent `ldapadd -c` run (mirrors the smime-seed pattern; swallows exit 68).*

*Live run 2026-12-29 (Phase 280.1): `codesign_targets: ["ldaps://localhost:636"]` gives exactly 1 HIGH row
(RSA-1024, SHA-1). Releases up to 5.35.0 gave none: they opened a plaintext
connection to port 636, and skipped a certificate returned as `userCertificate;binary`.*

### Detection paths (Phase 99 CTX-03 update)

Phase 99 added an **independent expiry classification branch** to `_classify_codesign_severity`
(D-07/D-08 in 99-CONTEXT.md). The scanner now detects two distinct failure modes for
code-signing certificates:

| Detection Path | Trigger Condition | Finding Title | Severity | Notes |
|---|---|---|---|---|
| Weak algorithm | RSA<2048, EC<256, or SHA-1/MD5 signing hash | CODE-SIGN/weak-algorithm | HIGH | Lab fixture (`uid=codesign-weak` RSA-1024/SHA-1) exercises this path |
| Certificate expired | `not_after` date is in the past | "Code-signing certificate expired: {subject}" | HIGH | Expiry stacks with weak-crypto: a weak+expired cert emits HIGH for both reasons |
| Certificate expiring soon | 0 < days-to-`not_after` ≤ 90 | "Code-signing certificate expiring within 90 days: {subject}" | MEDIUM | Independent of weak-crypto: a SAFE-crypto cert approaching expiry now emits a finding |

**Lab fixture coverage note:** The `ldaps-codesign-seed` cert uses a 100-year validity
period (`not_after` far in the future), so it exercises only the **weak-algorithm HIGH
path**. The **expiry HIGH** and **expiry MEDIUM** paths are covered by unit mocks in
`tests/test_codesign_expiry_classification.py` (expired fixture) and
`tests/test_codesign_findings_evaluator.py` (approaching-expiry fixture). No lab profile
change is required — the detection logic change is an independent code path that does not
alter the existing lab fixture's observable findings.

| User DN | Certificate | Expected Finding | Severity |
|---|---|---|---|
| uid=codesign-weak,ou=people,dc=chaos,dc=local | RSA-1024 / SHA-1 + CodeSigning EKU | CODE-SIGN/weak-algorithm | HIGH |

**Scanner validation command:**
```bash
PROFILE_ARGS="--profile ldaps" ./lab.sh up
# Put codesign_targets in the scan config (there is no target flag):
#   connectors:
#     codesign_targets: ["ldaps://localhost:636"]
quirk --config config.yaml --inventory-code-signing
```
**Expected:** CODE_SIGNING scanner returns 1 HIGH `CODE-SIGN/weak-algorithm` finding from the
ldaps profile (weak-algorithm path). Expiry paths (expired → HIGH, approaching ≤90 days → MEDIUM)
are not triggered by the lab fixture but are unit-tested via mock datetimes.

---

## Profile: dnssec

*BIND9 with weak DNSSEC zones (RSASHA1) on UDP/TCP 15353.*

```bash
PROFILE_ARGS="--profile dnssec" ./lab.sh up
```

> **Profile name note:** The Docker Compose profile is `dnssec` (compose is the source of truth). The v3 oracle used the service name `bind9` — that was a drift error, corrected here.

The lab serves one parent zone, `chaos.local`, and four signed or unsigned child zones from
`bind9/zones.conf`. The zone files under `bind9/zones/` are committed and the image copies them;
`bind9/generate-zones.sh` is run by hand, and only a manual run writes new zones with fresh keys, so
**key tags change on every regeneration and no oracle quotes one**. (Correction of 2026-12-30: this
paragraph used to say the zones are generated when the image is built, with new key tags on every
rebuild. They are not: a rebuild copies the committed files.) A container that is already running keeps
the zones it started with: rebuild the image (`./lab.sh up --build`, or
`docker compose --profile dnssec up -d --build`) after you regenerate them.
`tests/test_lab_dnssec_zones_276.py` checks the committed zone files offline. Apple silicon runs the
BIND image under amd64 emulation.

| Zone | Algorithm | Algorithm ID | Denial of existence | DS in `chaos.local` | Expected Finding (dashboard title) | Severity |
|------|-----------|-------------|---------------------|---------------------|-----------------------------------|----------|
| weak.chaos.local | RSASHA1 | 5 | NSEC | SHA-1 digest | `DNSSEC: RSASHA1` (SHA-1 collision-vulnerable) | CRITICAL |
| weak.chaos.local | RSASHA1 | 5 | NSEC | SHA-1 digest | `DNSSEC: NSEC` (zone enumeration by walking) | MEDIUM |
| weak.chaos.local | RSASHA1 | 5 | NSEC | SHA-1 digest | `DNSSEC: SHA1 DS` (the DS record uses a SHA-1 digest) | HIGH |
| unsigned.chaos.local | NONE | — | — | none | `DNSSEC: NONE` (unsigned zone, responses unauthenticated) | HIGH |
| safe.chaos.local | ECDSAP256SHA256 | 13 | NSEC3 | SHA-256 digest matching the key | (none — clean baseline) | — |
| broken.chaos.local | ECDSAP256SHA256 | 13 | NSEC3 | digest of a key the zone does not publish | `DNSSEC: DS MISMATCH` (DS key tag matches no DNSKEY) — the only finding | HIGH |

**CBOM note (Phase 255):** the CBOM classifier rates DNSSEC algorithms 13 (`ECDSAP256SHA256`) and
14 (`ECDSAP384SHA384`) at NIST level 0, so their algorithm components are labelled
`quantum-vulnerable` (earlier releases rated them level 1 and 3, `quantum-safe`). This adds no
finding: `safe.chaos.local` stays the clean baseline above, and the readiness score does not move.

**Scanner validation command:** DNSSEC scanning is config-driven — there is no DNSSEC target flag,
and `--targets-file` does not feed it. Add this fragment to the scan config (without
`dnssec_resolver` every query goes to port 53, not to the lab's 15353):
```yaml
connectors:
  enable_dnssec: true
  dnssec_targets:
    - weak.chaos.local
    - unsigned.chaos.local
    - safe.chaos.local
    - broken.chaos.local
  dnssec_resolver: "127.0.0.1:15353"
```
```
docker compose --profile dnssec up -d && sleep 5
quirk --config config.yaml
```
**Expected:** the DNSSEC scanner records endpoint rows for each zone on port 15353 (protocol `DNSSEC`). Both the report and the dashboard derive, from the live run of 2026-12-27 (Phase 276, evidence `276-evidence/live-lab/findings-summary.txt`, report list equal to the dashboard list), these five findings and no other (one CRITICAL, three HIGH, one MEDIUM):

| Host | Port | Severity | Title |
|------|------|----------|-------|
| weak.chaos.local | 15353 | CRITICAL | `DNSSEC: RSASHA1` |
| weak.chaos.local | 15353 | HIGH | `DNSSEC: SHA1 DS` |
| weak.chaos.local | 15353 | MEDIUM | `DNSSEC: NSEC` |
| unsigned.chaos.local | 15353 | HIGH | `DNSSEC: NONE` |
| broken.chaos.local | 15353 | HIGH | `DNSSEC: DS MISMATCH` |

`safe.chaos.local` (ECDSAP256SHA256 + NSEC3, DS matching its key) gives none, and `broken.chaos.local` gives exactly one title. There is no "DNSSEC checks not completed" finding in this lab; one would mean a regression (a parent that did not answer the DS or NSEC query). The dashboard lists the findings on the Identity page and in its findings list (`/api/scan/latest`), and the CLI writes the same findings to `findings-*.json` from the shared identity evaluator (Phase 256). A key-signing and a zone-signing key on one weak algorithm give one finding, not two.

**What this lab does and does not prove about DS (D-27).** The lab's single BIND server hosts the parent `chaos.local` and every child, so it shows the DS findings (`SHA1 DS`, `DS MISMATCH`) end to end but is **not** the proof that the scanner reads DS from the parent zone: the same server would answer a DS query asked of the child's own name too. The proof is the unit tests with a separate parent and child server, `tests/test_dnssec_truth_276.py::test_ds_is_read_from_the_parent_zone` and `::test_ds_at_the_child_is_never_used`.

**Correction of 2026-12-30 (Phase 282, ORACLE-07): the lab can now prove it.** The paragraph above is right about `bind9-dnssec` and its host scan on 15353, where `ds_queried` and `ns_queried` are both `127.0.0.1`. The same profile also starts separate servers, so a scan shows where DS is read:

| Address | Service | Holds |
|---------|---------|-------|
| 10.90.0.10 | `dnssec-parent` | `chaos.local` only: NS, glue at 10.90.0.11 and the DS records (weak: SHA-1, safe and broken: SHA-256; none for unsigned) |
| 10.90.0.11 | `dnssec-child` | `weak`, `safe`, `broken` and `unsigned` `.chaos.local`, with no DS records |
| 10.90.0.12 | `dnssec-resolver` | no zone; forwards `chaos.local` to the parent (the scan's `dnssec_resolver`) |
| 10.90.0.20 | `dnssec-prober` | the sensor image from `sensor.Dockerfile`; the scan runs from here |

None publishes a host port: the scanner sends every query to one port, so a host port cannot reach two servers, and the scan runs inside the network. The prober writes its report and database to `/tmp/out` inside the container and mounts nothing at `quirk-output`.

```bash
PROFILE_ARGS="--profile dnssec" ./lab.sh up
docker compose -p chaoslab --profile dnssec exec dnssec-prober quirk --config /scan-config.yaml
```

**Expected (in-network scan, live run of 2026-12-30, evidence `282-evidence/06-dnssec-after.txt`):** the same five findings as the host scan, and no other DNSSEC finding. Every DNSSEC row for `weak`, `safe` and `broken` records `ds_parent_zone=chaos.local`, `ds_queried=10.90.0.10` (the parent) and `ns_queried=10.90.0.11` (the child), so the scanner asks the parent for DS and the child for everything else:

| Zone | `ns_queried` | `ds_queried` | `chain_valid` | Finding |
|------|--------------|--------------|---------------|---------|
| weak.chaos.local | 10.90.0.11 | 10.90.0.10 | true | `DNSSEC: RSASHA1` CRITICAL, `DNSSEC: SHA1 DS` HIGH, `DNSSEC: NSEC` MEDIUM |
| safe.chaos.local | 10.90.0.11 | 10.90.0.10 | true | none |
| broken.chaos.local | 10.90.0.11 | 10.90.0.10 | false (`chain_broken_at` is the child) | `DNSSEC: DS MISMATCH` HIGH |
| unsigned.chaos.local | 10.90.0.11 | none (no DS asked) | none | `DNSSEC: NONE` HIGH |

`weak.chaos.local` also gets a CLOSED row on port 443 (`CLOSED: UNREACHABLE`), because a scan config needs a target and the lab serves no TLS there. A control `dig +norec` for DS asked of the child server (10.90.0.11) returns no answer for `weak`, `safe` and `broken`, while the parent (10.90.0.10) returns the DS record (`06-ds-control.txt`); that is why a DS read from the child would find none. The split zones are in `bind9-split/zones/`, written by `bind9-split/generate-zones.sh`, separate from `bind9/zones/`. The prober image is built from the repo checkout: rebuild it (`docker compose -p chaoslab --profile dnssec build dnssec-prober`) after you change the scanner. `lab.sh up` warns when that image is older than the newest commit under `quirk/` (added in Phase 282; `tests/test_lab_prober_stale_282.py`).

**A zone that answers SERVFAIL is not an unsigned zone (Phase 257).** Only a DNSKEY answer with
rcode NOERROR and no DNSKEY record is an unsigned zone, so only `unsigned.chaos.local` may give
`DNSSEC: NONE`. A zone whose nameserver answers SERVFAIL, REFUSED or NXDOMAIN (or does not answer)
gives no unsigned-zone row and no `DNSSEC: NONE` finding: when another zone answered it gets one
per-target error row (port 0, protocol `ERROR`), which both surfaces show as an INFO
"Informational protocol observation" and which counts as one scan error; when no zone answered the
DNSSEC phase is skipped with reason `unexpected-response` (one `ADVISORY` row; the report shows the
INFO "Connector skipped — no target answered" and the dashboard shows no finding).

**Ports:** 15353/udp, 15353/tcp (service: bind9-dnssec); the split servers publish none (10.90.0.10, .11, .12 and the prober at .20, on port 53 inside the network)

---

## Profile: saml

*simpleSAMLphp IdP with weak signing cert (RSA-1024 / SHA-1) on port 8080. Note: shares port 8080 with Keycloak's container-internal port; no host conflict because Keycloak uses `expose:` not `ports:` for 8080.*

```bash
PROFILE_ARGS="--profile saml" ./lab.sh up
```

> **Drift fixes vs v3 oracle:** Profile name corrected from `simpla-samlphp` to `saml`; port corrected from `8880` to `8080` (compose is the source of truth per D-14).

| Port | Service | Certificate | Expected Finding | Severity |
|-----:|---------|-------------|-----------------|----------|
| 8080 | simplesamlphp | RSA-1024 signing cert | Weak SAML signing certificate: RSA-1024 | CRITICAL |
| 8080 | simplesamlphp | SHA-1 algorithm URI | SHA-1 algorithm URI detected in SAML metadata | HIGH |

**Scanner validation command:** SAML scanning is config-driven — the scanner reads
`connectors.saml_targets`, not a targets file. Add this fragment to the scan config:
```yaml
connectors:
  enable_saml: true
  saml_targets:
    - http://localhost:8080/simplesaml/saml2/idp/metadata.php
```
```
docker compose --profile saml up -d && sleep 10
quirk --config config.yaml --allow-internal-targets
```
(`--allow-internal-targets` is needed because the metadata URL is on loopback.)
**Expected:** SAML scanner returns 1 CRITICAL finding for RSA-1024 signing certificate and optionally 1 HIGH finding if SHA-1 algorithm URI is present in metadata. Findings appear on the dashboard's Identity page (source="saml") and are merged into its findings list; since Phase 210 the CLI also writes them to `findings-*.json`.

---

## Profile: kerberos

*Samba AD-DC for Kerberos etype enumeration, published on host ports 88 (10088 on macOS) and 389.*

```bash
PROFILE_ARGS="--profile kerberos" ./lab.sh up
```

> **Drift fix vs v3 oracle:** Profile name corrected from `samba-dc` to `kerberos` (compose is the source of truth per D-14).

> **Host port on macOS.** The system KDC holds `*:88`, so on macOS `lab.sh` publishes the KDC on host
> port **10088** (`KDC_HOST_PORT`, container port stays 88) and prints one line saying so; Linux keeps 88.
> LDAP stays on 389 (`KDC_LDAP_HOST_PORT` overrides it). Check what holds a port with
> `netstat -an -p tcp | grep -E '\.88 .*LISTEN'`. **Scanner limit:** `kerberos_scanner.py` always probes
> port 88 (`KDC_PORT = 88`), so a host-side scan of a macOS lab cannot reach the remapped KDC; scan it
> from inside the lab network, or on Linux.

> **Re-measured 2026-10-23 (Phase 230, real Samba KDC).** An earlier revision of this oracle
> expected `rc4-hmac` (23) and `aes128-cts-hmac-sha1-96` (17), both HIGH (AES-128 is no longer
> rated weak anywhere, since Phase 256). The real KDC does not
> offer them: probed as the default principal `Administrator` (realm `QUIRK.LAB`) it answered
> KRB_ERROR 25 (pre-authentication required) with etypes **[18] only**, so the lab as provisioned
> produces no weak-etype finding. The previous probe principal `nobody` got KRB_ERROR 6 (principal
> unknown). The measurement used the host path `127.0.0.1:18088` (a scratch compose override),
> because the macOS host KDC already holds `*.88` (before the 10088 remap described above, `lab.sh up`
> for this profile failed there with "ports are not available ... bind: address already in use").

> **IP-literal targets since Phase 266.** The 2026-10-23 measurements below that used an
> IP-literal target ran the scanner with the address itself as the realm; they are kept as
> history. The scanner no longer does that: for an IP target it sends one AS-REQ under the
> placeholder realm `QUIRK-REALM-PROBE.INVALID` (a wrong-realm reply that names a realm is
> adopted), then reads `defaultNamingContext` from this DC's rootDSE on port 389. Expected here:
> `DC=quirk,DC=lab` gives realm `QUIRK.LAB`, and the target then gives the same `etype:18` row as
> `dc.quirk.lab`. If neither step names a realm, the target gets one `kerberos-unreachable` row
> with the reason "realm unknown: the target is an IP address, the KDC reply did not name a realm,
> and the directory did not expose one; use the KDC's host name", counted as a scan error. Live KDC
> measurement, 2026-12-22, target `127.0.0.1` with the KDC on the scratch override `127.0.0.1:18088`:
> the KDC answers the placeholder AS-REQ with KRB_ERROR 6 echoing the placeholder, so step 1 names
> no realm; the rootDSE gives `DC=quirk,DC=lab`, so the realm is `QUIRK.LAB` (3 of 3 runs), and a
> full scan stored the `etype:18` row under `QUIRK.LAB`. The first live run the same day got a
> realm-unknown row because the rootDSE read used a subtree search, which Samba rejects; it is now a
> base-scope search.

> **Live result, 2026-12-27 (Phase 276, scratch ports, names `dc.*` mapped to `127.0.0.1`, KDC on
> `127.0.0.1:18088` and LDAP on `18389`; three runs per case, old scanner and new scanner).** The real
> realm is `QUIRK.LAB`. Evidence is in the phase directory, not in this repo.
>
> | Case | Old scanner | New scanner |
> |---|---|---|
> | Host name whose last two labels are the real realm | `etype:18` under `QUIRK.LAB`, 3 of 3 | the same, 3 of 3, no extra probe |
> | IP target `127.0.0.1` | `etype:18` under `QUIRK.LAB`, 3 of 3 | the same, 3 of 3 (one run waited out a dropped request) |
> | Host name with a wrong first guess (`dc.quirk.corp.com`, first realm `CORP.COM`) | `kerberos-etypes-unavailable-principal-unknown` under `CORP.COM`, 3 of 3 | one run `etype:18` under `QUIRK.LAB`, found through the rootDSE; one `kerberos-unreachable` (dropped requests); one principal unknown under `CORP.COM` with `realms_tried` showing `QUIRK.LAB` unreachable |
> | Wrong first guess, account that does not exist | principal unknown under `CORP.COM`, 3 of 3 | principal unknown under `QUIRK.LAB` with `realms_tried`, 2 of 3; one `kerberos-unreachable` |
> | IP address with nothing listening | `kerberos-unreachable`, "realm unknown ...", 3 of 3 | `kerberos-unreachable`, "the KDC did not answer ...", 3 of 3 |
>
> **Samba answers an unknown realm with error 6 and echoes the realm it was asked**, so the reply
> and the placeholder reply name nothing here; the realm is found through the rootDSE. **This lab KDC
> drops about half of all requests**: 48 tries per leg, interleaved old and new scanner, gave TCP
> zero-byte closes 26 of 48 (old) against 27 of 48 (new) and UDP timeouts 22 of 48 against 21 of 48. The
> rates are the same for both scanners, so the lab drops requests, not the scanner, and one run can
> still miss the realm. More realms tried means more chances to meet a drop.
> **Not measured:** the reply shapes of a real Microsoft Active Directory domain controller (error 68
> naming the real realm). Only Samba was run live; the Microsoft and MIT shapes are covered by tests
> that replay those replies.

| Port | Service | Etype ID | Etype Name | Expected Row | Severity |
|-----:|---------|---------|-----------|-----------------|----------|
| 88 | samba-dc | 18 | aes256-cts-hmac-sha1-96 | `etype:18:aes256-cts-hmac-sha1-96` KERBEROS endpoint, no finding | SAFE |

Known issues the lab exposes:

- Intermittent TCP drops, and what they yield now. The Samba KDC closes TCP connections with no
  reply byte: 6 of 18 inside the container in the first measurement, and 42 of 90 direct probes
  across two runs through Docker Desktop's port mapping on 2026-10-23. The scanner retries such a
  connection once over TCP, then falls back to UDP, and the UDP answer is checked exactly like a
  TCP answer (230-08). A UDP probe that fails is `kerberos-unreachable`, never
  `kerberos-no-preauth`: that row appears only for an AS-REP that answers the probe, which this KDC
  never sends. Measured on 2026-10-23 after the change, 65 real scans against this KDC through the
  remapped port: 0 `kerberos-no-preauth` rows. `Administrator` (20 scans, realm `QUIRK.LAB`) gave
  `etype:18` 18 times and `kerberos-unreachable` 2 times (a UDP reply that did not come back
  through Docker Desktop's UDP proxy); `nobody` (20) gave principal-unknown 16 times and unreachable
  4; the IP-literal realm (20) gave principal-unknown 17 times and unreachable 3; 5 scans at the
  default 10 s timeout all gave `etype:18`. Before the change, 7 of 20 Administrator scans and 12 of
  20 `nobody` scans gave a false `kerberos-no-preauth`. A scan of this lab can therefore show the
  `etype:18` row or, when UDP does not answer, `kerberos-unreachable`. UDP is used only after one of these, the same set as the operators
  guide lists: a TCP connect failure (refused, timed out, unreachable, or a name that does not
  resolve); a peer that sends no reply byte before the timeout; a failed send; any other socket
  error before the first reply byte; a zero-byte TCP close or reset after which the one retry
  also gets no reply byte (it closes, resets, runs out of the remaining deadline, or fails to
  connect, send or read), or that cannot be retried (under 0.25 s of the deadline left, or the
  address the first attempt reached is unknown); or a Kerberos error other than
  codes 25/6.
- The `samba-dc` healthcheck is a bash TCP connect to port 88 inside the container (the image has no
  `smbclient`), and the container reports healthy once the KDC accepts a connection.
- The scanner probes port 88 only, so a host-side scan of a macOS lab, where the KDC is published on
  10088, cannot reach it.

Port 389 (LDAP) is also published by `samba-dc`, but no scanner code emits a finding for it; an
earlier revision of this oracle listed an INFO "LDAP service exposed on standard port" row that no
code path produces, and it has been removed.

**Scanner validation command:** Kerberos scanning is config-driven — `--targets-file` does not feed
it. Set `connectors.enable_kerberos: true` and `connectors.kerberos_targets: ["dc.quirk.lab"]` in the
scan config (it needs the `[identity]` extra; the target must be an FQDN whose last two labels
give the realm `QUIRK.LAB`, and `dc.quirk.lab` needs a local hosts entry you add pointing at the
lab host). Measured 2026-10-23, before Phase 266: the IP-literal target `127.0.0.1` made the scanner
use `127.0.0.1` as the realm, and the KDC answered KRB_ERROR 6, so the scan yielded
`kerberos-etypes-unavailable-principal-unknown` and never the etypes. Since Phase 266 an IP target
discovers its realm instead (see the note above; not yet measured live). Then:
```
docker compose --profile kerberos up -d && sleep 15
quirk --config config.yaml
```
**Expected (as measured):** one KERBEROS endpoint `etype:18:aes256-cts-hmac-sha1-96` (SAFE) and no weak-etype finding; when TCP drops and UDP does not answer, a `kerberos-unreachable` row instead (measured above), never `kerberos-no-preauth`. Weak-etype findings (`Kerberos weak etype: ...`: DES CRITICAL, `rc4-hmac` HIGH) are derived by the shared identity evaluator and so appear on the Identity page, in `/api/scan/latest` and in the CLI `findings-*.json` alike; AES-128 and AES-256 are never weak. This lab as provisioned does not offer a weak etype, so it yields none.

---

<!-- DAR / messaging profile sections appended by plan 40-03 below this line -->

---

## Profile: database

*PostgreSQL + MySQL with SSL explicitly disabled. Phase 27 DAR scanner targets — literal scanner output strings shown in `Expected condition / tag`.*

```bash
PROFILE_ARGS="--profile database" ./lab.sh up
```

| Port | Service | Engine | Expected protocol | TLS in Transit | Encryption-at-Rest | Expected condition / tag | Notes |
|-----:|---------|--------|-------------------|----------------|-------------------|--------------------------|-------|
| 25432 | postgres-ssl-off | PostgreSQL 15 | POSTGRESQL | OFF | none | DB_POSTGRESQL_SSL_OFF → `protocol=POSTGRESQL, service_detail=PostgreSQL/ssl-off` (HIGH) | `SHOW ssl` returns 'off'; db_connector.py L101 |
| 25432 | postgres-ssl-off | PostgreSQL 15 | POSTGRESQL | partial | none | `protocol=POSTGRESQL, service_detail=PostgreSQL/plaintext-connections-allowed (N non-SSL)` (HIGH) | `pg_stat_ssl` shows non-SSL connections; db_connector.py L137 |
| 23306 | mysql-ssl-off | MySQL 8 | MYSQL | OFF | none | DB_MYSQL_SSL_OFF → `protocol=MYSQL, service_detail=MySQL/ssl-off` (HIGH) | `SHOW STATUS LIKE 'Ssl_cipher'` empty; db_connector.py L227 |

Connector config fragment for this profile (the database is set explicitly because the default is `postgres`; MySQL needs PyMySQL>=1.2.4):

```yaml
connectors:
  enable_db: true
  pg_targets: ["localhost:25432"]
  pg_scanner_user: quirk_scanner
  pg_scanner_password: quirk_scanner
  pg_scanner_database: quirk_db
  mysql_targets: ["localhost:23306"]
  mysql_scanner_user: quirk_scanner
  mysql_scanner_password: quirk_scanner
```

**Reference:** Scanner: `quirk/scanner/db_connector.py`. Risk titles via risk_engine `evaluate_db_endpoints`. Oracle aliases (`DB_POSTGRESQL_SSL_OFF`, `DB_MYSQL_SSL_OFF`) used by `docs/UAT-SERIES.md`.

---

## Profile: multihost

*999.110 — **31 INDEPENDENT HOSTS** on their own `/24` (`labnet`, 10.80.0.0/24), each with a
different crypto posture, chosen to span the scanner's finding domains. Additive: it re-homes nothing
and touches no other profile's expectations.*

*The "ten hosts" wording this section carried until 2026-09-14 described the original thin slice.
The profile has grown to 31 targets + `mh-prober` + `mh-storage-seed` (33 `mh-*` services); the
scan config has listed all 31 `/32`s for some time. Enumerate rather than trusting this sentence:*
`grep -cE '^  mh-[a-z0-9-]+:' docker-compose.yml`

**No published ports.** Every service uses `expose:` only, so the subnet is unreachable from a macOS
Docker Desktop host by design. Scans run from `mh-prober`, the same pattern `segmented-network`
established in Phase 152. `mh-kdc` reports healthy when TCP 88 accepts a connection inside the
container; the image has no `smbclient`.

```bash
PROFILE_ARGS="--profile multihost" ./lab.sh up

# ⚠ REBUILD THE PROBER FIRST IF ANY quirk/ CODE CHANGED SINCE THE IMAGE WAS BUILT.
# `lab.sh up` runs `compose up -d` with NO `--build`, so an existing chaoslab-mh-prober
# image is reused silently. On 2026-09-14 this made a scan report 91/100 from the
# superseded scoring v2 while main was on v3 (the same evidence scores 15/100). The
# run exits 0 and prints a confident number either way — there is no warning.
#   docker compose -p chaoslab --profile multihost build mh-prober
#   docker compose -p chaoslab --profile multihost up -d --force-recreate mh-prober
#   docker exec chaoslab-mh-prober-1 python -c \
#     "from quirk.intelligence.scoring import SCORING_VERSION; print(SCORING_VERSION)"
# The `-p chaoslab` is REQUIRED — without it compose derives the project name from the
# directory and tags a DIFFERENT image (quantum-chaos-enterprise-lab-mh-prober) that the
# running container never picks up.

docker exec chaoslab-mh-prober-1 \
  quirk --config /scan-config.yaml --allow-internal-targets --allow-cleartext-broker-probe

# reports land in ./quirk-output (bind-mounted to /out); then on the host:
#   quirk serve --port 8512 --no-open
```

Note `quirk` takes no `scan` subcommand and no `--targets` flag — `--config` is required or it drops
into the interactive wizard. `--allow-internal-targets` is required because 10.80.0.0/24 is RFC1918.

**`quirk serve` has no `--db-path` flag** (its only options are `--port`, `--host`, `--no-open`,
`--insecure`); it discovers the canonical `./quirk-output/quirk.db`. This section printed
`quirk serve --db-path quirk-output/quirk.db` until 2026-09-14 — that command exits 2 with
`unrecognized arguments`. Corrected after running it.

### Per-host results — MEASURED 2026-09-14, scoring v3

Every row below is derived from `findings-20260914-142606.json` by
`scripts/gen_multihost_oracle_table.py`, not from the compose file's intent. **Regenerate rather
than hand-editing** after any re-measurement:

```bash
.venv/bin/python quantum-chaos-enterprise-lab/scripts/gen_multihost_oracle_table.py \
  quirk-output/findings-<stamp>.json
```

The **Intended posture**
column is what the host was BUILT to be; **Measured findings** is what the scanner actually emitted.
Where the two disagree, the row is left disagreeing — see "Postures that do not surface" below. Two
consecutive runs (14:21 v2-scored, 14:26 v3-scored) produced **byte-identical** per-host findings,
so detection here is reproducible and the scoring-model change moved no finding.

> **Phase 256 note on the INFO counts below.** They were measured on 2026-09-14, when every closed port in
> `ports_tls` produced an INFO `Informational protocol observation`. Since Phase 256 a closed port yields no
> finding on either surface, so the INFO counts in this table (and the INFO:9 / INFO:13 figures quoted after
> it) are now lower. The estate was not re-scanned; the CRITICAL, HIGH, MEDIUM and LOW counts do not depend
> on closed ports.

| Host IP | Service | Intended posture | Measured findings (2026-09-14) | Severity counts |
|---|---|---|---|---|
| 10.80.0.10 | mh-edge-legacy | nginx, TLS 1.0/1.1 + weak ciphers | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.11 | mh-edge-expired | nginx, expired certificate | **expired cert**, untrusted CA, QV RSA key, legacy ciphers | **CRITICAL:1** MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.12 | mh-edge-rsa1024 | nginx, RSA-1024 key | **undersized RSA key**, untrusted CA, legacy ciphers | **HIGH:1** MEDIUM:1 LOW:1 INFO:11 |
| 10.80.0.13 | mh-edge-sha1 | nginx, SHA-1 signed cert | untrusted CA, QV RSA key, legacy ciphers. Phase 238 note: gains the same HIGH `TLS certificate uses a weak signature hash`; severity counts not re-measured, see ledger 261109-multihost-oracle-remeasure-39-targets | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.14 | mh-edge-chainbroken | nginx, missing intermediate | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.15 | mh-legacy-intranet | plaintext HTTP only | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.16 | mh-intranet-wiki | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.17 | mh-intranet-tickets | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.18 | mh-intranet-jenkins | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.19 | mh-intranet-fileshare | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.20 | mh-app-crownjewel | nginx, modern TLS — the CROWN JEWEL | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.21 | mh-intranet-printsrv | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.22 | mh-intranet-monitoring | plaintext HTTP | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.30 | mh-db-finance | Postgres 16.6, no TLS | _INFO only — no actionable finding_ | INFO:11 |
| 10.80.0.31 | mh-cache-session | Redis 7.4.1, no TLS/auth | handshake blocked. Phase 265 note (2026-12-22): expected REDIS-PLAIN "Plaintext Redis listener (no auth)" HIGH instead of the handshake-blocked MEDIUM; severity counts not re-measured, see Series 265 HUMAN-UAT | MEDIUM:1 INFO:11 |
| 10.80.0.40 | mh-identity-dc | OpenLDAP, 389 cleartext + 636 | _INFO only — no actionable finding_ | INFO:11 |
| 10.80.0.41 | mh-saml-idp | simplesamlphp IdP metadata ⚠️ amd64-only image — see note below | **plaintext HTTP** | **HIGH:1** INFO:10 |
| 10.80.0.50 | mh-storage-archive | S3 (moto); 1 SSE-S3 + 1 UNENCRYPTED bucket | **plaintext HTTP** | **HIGH:1** (OBSERVED 2026-10-01, scoped scan; see note below) |
| 10.80.0.60 | mh-pki-ca | step-ca 0.28.1 | expiring <30d, untrusted CA, QV ECDSA key | MEDIUM:3 INFO:11 |
| 10.80.0.70 | mh-ssh-jump | OpenSSH server | _INFO only — no actionable finding_ | INFO:11 |
| 10.80.0.101 | mh-vpn-gateway | expired certificate | **expired cert**, untrusted CA, QV RSA key, legacy ciphers | **CRITICAL:1** MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.102 | mh-mail-relay | expired certificate | **expired cert**, untrusted CA, QV RSA key, legacy ciphers | **CRITICAL:1** MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.103 | mh-vendor-portal | expired certificate | **expired cert**, untrusted CA, QV RSA key, legacy ciphers | **CRITICAL:1** MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.104 | mh-backup-console | expired certificate | **expired cert**, untrusted CA, QV RSA key, legacy ciphers | **CRITICAL:1** MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.105 | mh-devtest-api | self-signed certificate | **self-signed cert**, QV RSA key, legacy ciphers | **HIGH:1** MEDIUM:1 LOW:1 INFO:11 |
| 10.80.0.106 | mh-staging-web | self-signed certificate | **self-signed cert**, QV RSA key, legacy ciphers | **HIGH:1** MEDIUM:1 LOW:1 INFO:11 |
| 10.80.0.107 | mh-iot-controller | self-signed certificate | **self-signed cert**, QV RSA key, legacy ciphers | **HIGH:1** MEDIUM:1 LOW:1 INFO:11 |
| 10.80.0.108 | mh-erp-frontend | legacy TLS | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.109 | mh-hr-portal | legacy TLS | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.110 | mh-payroll | legacy TLS | untrusted CA, QV RSA key, legacy ciphers | MEDIUM:2 LOW:1 INFO:11 |
| 10.80.0.111 | mh-db-hr | MySQL plaintext | unknown service | MEDIUM:1 INFO:10 |
| 10.80.0.200 | mh-prober | QU.I.R.K. sensor image | _n/a — scan origin, not a target_ | n/a |

> **⚠️ `mh-saml-idp` on aarch64 Linux.** `kenchan0130/simplesamlphp:1.19.7` is published for
> **amd64 only** — the one image of this lab's 28 without arm64, verified against the registry
> manifests. On a plain aarch64 Linux host with no binfmt handler it exits 255 with
> `exec format error`, and the SAML rows above read **0 findings** instead of `HIGH:1 INFO:10`.
> That is an environment gap, **not** an oracle error: register emulation
> (`docker run --privileged --rm tonistiigi/binfmt --install amd64`) and re-run before filing a
> divergence. Docker Desktop on Apple Silicon emulates this silently, so the numbers above are
> what a Mac sees without any extra step. See `docs/chaos-lab.md` §3.32.

**Aggregate observed (2026-09-14, live run, scoring v3):** 37 hosts scanned / 0 undetermined,
**400 findings** — **5 CRITICAL / 14 HIGH / 33 MEDIUM / 16 LOW / 332 INFO**; 370 endpoints,
38 assessable. Readiness **15/100 POOR** — `computed 61, limited to 15 by 5 open CRITICAL
findings`. Confidence 64/100. **28 of 31 hosts carry actionable (non-INFO) findings.** Reports
generated: findings JSON, run-stats, executive summary, technical findings, scorecard, roadmap,
intelligence JSON, CBOM (JSON + XML), HTML, DOCX — 11 files. PDF generation fails **inside the
prober** (no Playwright browser in the sensor image); export the PDF from the dashboard's `/print`
view on the host instead.

> **Phase 220 (2026-10-01):** this aggregate was measured while `.50` ran MinIO. With moto,
> `.50` carries one plaintext-HTTP HIGH instead of two (OBSERVED in a scoped scan; see the `.50`
> note below the per-host table). A fresh full-estate run would therefore be expected to show
> **13 HIGH**. That figure is DERIVED and has not been measured. The full estate was not re-scanned
> in Phase 220, so the 14 HIGH above stays as the dated measurement it is.

*"37 hosts scanned" against 31 targets is not an error, and the surplus is worth knowing because it
is where the connector evidence lives. `select distinct host` for this `scan_run_id` returns exactly
**31 subnet hosts + 6 connector-derived pseudo-hosts**:*

```
postgresql://10.80.0.30:5432                                    (DB connector)
arn:aws:s3:::finance-archive-plain                              (S3 — the UNENCRYPTED bucket)
arn:aws:s3:::finance-archive-encrypted                          (S3 — the SSE-S3 bucket)
http://10.80.0.41:8080/simplesaml/saml2/idp/metadata.php        (SAML connector)
email_scanner                                                   (pseudo-host)
broker_scanner                                                  (pseudo-host)
```

*The findings JSON separately carries 33 distinct `host` values — the 31 targets plus
`email_scanner` and `broker_scanner`; the four URI-shaped connector endpoints are inventoried and
scored but emit no finding rows of their own.*

### Score behaviour under scoring v3 — the P1 denominator blindness is FIXED

**This section previously documented a P1: the scanner detected everything and the SCORE was blind
to it.** On 2026-09-13 this 31-host estate — 5 CRITICAL, 14 HIGH, 29% of certificates expired —
scored **91/100**, and adding badly-configured hosts moved the number by zero, because every
penalty was `-_ratio(count, denom) * weight` with `denom = totals.endpoints`, the PROBE count (370),
rather than the assessable-endpoint count (38). The old guidance was "lead with the FINDINGS, not
the headline score."

**Scoring v3 (SCORING_VERSION 3.0, merged to `main` 2026-09-14) resolves it.** Re-measured the same
day against the same estate:

| Model | Score | Rating | Cap reason |
|---|---|---|---|
| v2 (2026-09-13, and any stale prober image) | 91/100 | FAIR (capped) | `Band capped at FAIR: 5 CRITICAL finding(s) open` |
| **v3 (current)** | **15/100** | **POOR** | `5 open CRITICAL findings — score limited to 15 (computed 61)` |

Measured v3 subscores and drivers for this estate:

| Subscore | Value | | Driver | Points |
|---|---|---|---|---|
| `hygiene` | 10/25 | | Legacy TLS versions present | **-9** |
| `modern_tls` | 10/25 | | Plaintext HTTP exposure | **-9** |
| `identity_trust` | 10/25 | | Expired certificates | **-8** |
| `agility_signals` | 25/25 | | PQC-hybrid key exchange (X25519MLKEM768) | **+8** |
| `data_at_rest` | 21/25 | | Assessment visibility blockers | **-5** |
| `data_in_motion` | `null` — UNASSESSED | | | |

`domains_assessed: 5 of 6`, `score_divisor: 1.25`. **`data_in_motion` is UNASSESSED despite 10
plaintext-HTTP endpoints and legacy TLS across the estate** — that is not obviously right and is
worth a look before it is shown to a client; it is recorded here as observed, not endorsed.

**The demo guidance is therefore REVERSED from the previous revision: the v3 score now defends
itself and can be led with.** Do not carry forward the old "lead with findings, the score is
misleading" caveat — it described v2.

**⚠ Verify the prober is on v3 before quoting any score from this profile.** A stale
`chaoslab-mh-prober` image silently reproduces the old 91/100 (see the rebuild note in the command
block above). The two models differ by **76 points** on identical evidence.

**Under scoring v4 (Phase 234, measured 2026-10-27), v3 is no longer current:** the prober must
print `SCORING_VERSION` **4.0**, and one that prints 3.0 is stale in the same way. The same
2026-09-14 run (370 endpoint rows), rescored from its stored endpoints without a new scan, reads
**18/100 POOR** (`7 open CRITICAL findings — score limited to 18 (computed 71)`) under v4 and
17/100 (`computed 69`) under v3 on that same rescoring path; the v3 rows above are the
2026-09-14 record as written to that run's intelligence file.

#### Cross-surface parity — RESOLVED in Phase 210 (was: open defects, recorded 2026-09-14)

**Update (2026-09-27, Phase 210 / XSURF-01..04):** the three divergences this section originally
recorded are now closed on `main`, not merely tracked. The dashboard's dual-`use` SAML certificate
is deduped `(host, port, cert serial)` in the shared `evaluate_identity_endpoints()` evaluator
(XSURF-01); the CLI now emits that same SAML finding through the identical shared evaluator instead
of omitting it (XSURF-02); and the no-`scan_id` "latest scan" branch resolves by `scan_run_id`
equality instead of a bare 5-minute time window, so two runs no longer merge into one inflated
response (XSURF-03, `quirk/dashboard/api/routes/scan.py::get_latest_scan`). A three-number
regression gate — `tests/test_cross_surface_parity.py::test_xsurf04_three_number_cross_surface_equality`
(XSURF-04) — asserts headline score, CRITICAL count and certificate count are equal across both
pipelines for one `scan_run_id`, and was demonstrated failing against two independently
reintroduced double-counts before being pinned green (see `210-05-SUMMARY.md`). **A live re-run of
this exact 31-host estate to confirm both pipelines now report identical numbers end-to-end is
deferred** — parity is proved at the XSURF-04 gate, not by a fresh scan of this profile, as of this
writing.

The three original findings are retained below as the historical record of the closed defect, per
this repository's convention of marking superseded rationale rather than deleting it. **This is no
longer current behaviour.**

Measured against the run on 2026-09-14 (pre-Phase-210, `main` at that date). All three were
reproducible and client-visible at the time:

| Surface | Score | CRITICAL | Certificates |
|---|---|---|---|
| CLI / report artifacts | **15** (computed 61) | **5** | 17 observed |
| Dashboard `/api/scan/latest` pinned to this `scan_run_id` | **19** (computed 76) | **7** | 17 |
| Dashboard `/api/scan/latest` with no `scan_id` | **19** (computed 76) | **14** | **34** |

1. **The dashboard emitted `Weak SAML signing certificate: RSA-1024` TWICE** for the same
   `10.80.0.41:8080` — identical host, port and title. That duplicate took CRITICAL from
   6 to 7, and CRITICAL count drives the score cap. **Closed by XSURF-01's `(host, port, cert
   serial)` dedupe.**
2. **The CLI omitted the SAML finding entirely** — `grep SAML` over the findings JSON returned
   nothing, even though the CLI's own `evidence_summary` carried
   `identity_saml_weak_signing_ratio: 0.0054`. It scored the weakness and never reported it.
   **Closed by XSURF-02's extraction of SAML finding synthesis into the shared
   `evaluate_identity_endpoints()` evaluator, which the CLI now calls.**
3. **`SESSION_BRACKET = timedelta(minutes=5)`** (`quirk/dashboard/api/routes/scan.py`): the
   no-`scan_id` branch resolved endpoints by a time window around `MAX(scanned_at)` with **no
   `scan_run_id` filter**, so two scans less than 5 minutes apart MERGED. Two runs 4m26s apart
   produced 34 certificates (17x2) and 14 CRITICAL. This was previously recorded as documented and
   accepted at `202-REVIEW.md` WR-02(b) — but only as a `score_lift` divergence, not as headline
   score and CRITICAL-count inflation. **Closed by XSURF-03: the branch now resolves by
   `scan_run_id` equality when the latest row has one, falling back to the `SESSION_BRACKET` window
   only for legacy rows with a NULL `scan_run_id`.** Re-scanning within 5 minutes during a demo is
   no longer expected to merge two runs, provided both carry a `scan_run_id`.

#### What the score no longer does

The v2-era observations below are retained as the historical record of what the old model did. They
are **not** current behaviour; v3 was measured on the same estate above.

- v2: widening `ports_tls` RAISED the score on identical infrastructure (89 with `endpoints=54`
  vs 91 with `endpoints=219`).
- v2: taking HIGH findings from 3 to 11 moved the score by zero.
- v2: `identity_expired_ratio` (weight 14.0) divided 5 expired certs by `endpoints = 370`, giving
  `-0.19`, which rounded away; the same evidence over `certs_observed = 17` would be `-4.1`.

The open question that drove this — whether `denom` should be `assessable_endpoint_count` — is filed
at `.planning/todos/pending/readiness-score-denominator-is-probe-count-not-assessable-endpoints.md`.
**Do not "fix" the scorer to make this lab look worse.** 999.113 D5 stands: never tune to a target.
### LIMITATION — postures that do not surface as findings (honest gaps, not fabricated expectations)

These sections exist so the oracle records what the lab ACTUALLY produces rather than what the host
line-up implies it should. **Do not "fix" the oracle to claim findings these hosts do not emit.**

#### (a) Three hosts return INFO only

`mh-db-finance` (Postgres), `mh-identity-dc` (LDAP) and `mh-ssh-jump` (SSH) are **reachable and
correctly inventoried** — the prober's TCP probe confirms all three OPEN, and each yields 11 INFO
findings — but none produces an actionable finding in this configuration. `enable_db` is set and the
port is in `ports_tls`, and it still did not fire. Not diagnosed further; the port-scope ↔
connector-suppression interaction (Phase 121) is the prime suspect and is named as a known unknown in
`.planning/backlog/999.110-multi-host-lab-topology/IDEA.md`.

#### (b) Scored, but absent from the CLI findings — the evidence carries it, `findings-*.json` does not

**This is the more dangerous class, because the host looks clean in the CLI findings while the
weakness is silently moving the score.** The dashboard does surface the S3 and Postgres postures: its Data at
Rest page derives HIGH rows for an `s3/unencrypted` bucket and a PostgreSQL `ssl-off` or
`plaintext-connections-allowed` posture (`quirk/dashboard/api/routes/scan.py:593` `_derive_dar_findings`,
`:649`, `:690`), and the SAML case is covered below. The gap is the CLI report pipeline (corrected 2026-10-13,
Phase 224; this heading used to say "never reported"). Confirmed by reading `evidence_summary` against the same
run's findings JSON:

| Host | Intended posture | In `evidence_summary` | In findings |
|---|---|---|---|
| `mh-storage-archive` 10.80.0.50 | 1 UNENCRYPTED S3 bucket | `dar_storage_unencrypted_count: 1` ✅ | ❌ in CLI — its HIGH is `Plaintext HTTP` on 9000 (the DASHBOARD Data at Rest page lists the unencrypted bucket as HIGH) (was 2 HIGHs on 9000/9001 while it ran MinIO; see note below) |
| `mh-db-finance` 10.80.0.30 | Postgres, no TLS | `dar_db_plaintext_count: 1` ✅ | ❌ in CLI (INFO only) — the DASHBOARD Data at Rest page lists it as HIGH |
| `mh-saml-idp` 10.80.0.41 | weak SAML signing | `identity_saml_weak_signing_ratio: 0.0054` ✅ | ❌ in CLI — but the DASHBOARD emits it, twice (see cross-surface parity above) |

The previous revision of this oracle claimed 10.80.0.50 produced an "unencrypted-bucket finding
| **HIGH:2**". The severity COUNT was right and the MEANING was wrong — both HIGHs were plaintext-HTTP
on the MinIO API and console ports. A count-only oracle cannot catch that; this is why the per-host
table above carries measured finding TITLES, not just counts.

**Phase 220 (2026-10-01, D-01R): .50 now runs moto, not MinIO, and is HIGH:1.** MinIO's images
became unpullable from every channel, so the lab's S3 services run `motoserver/moto:5.2.3`
(Apache-2.0). They kept their MinIO-era names until Phase 282 renamed them. moto has no web console, so the second
plaintext-HTTP HIGH (MinIO's :9001 console) is gone. :9001 now reads as an INFO "Informational
protocol observation" before Phase 256; since then a closed port yields no finding, so :9001 and every
other closed port in `ports_tls` add nothing to a count. The `.50` row above is a
**hand-edited exception** to this table's generated-from-one-run provenance. It was OBSERVED in a scan
from `mh-prober` scoped to `10.80.0.50/32` with this profile's `ports_tls` and only the S3 connector
enabled: `.50` HIGH:1 (`Plaintext HTTP service detected` on 9000). The S3 connector reported
`finance-archive-plain` as `S3/unencrypted` HIGH and `finance-archive-encrypted` as `S3/sse-s3`
with no severity. The INFO count is left off on purpose. The scoped run's INFO:13 is not comparable to
the 2026-09-14 full-estate run's INFO:9, and the full estate was not re-scanned. Regenerating
with `scripts/gen_multihost_oracle_table.py` from the 2026-09-14 findings JSON would re-emit the
stale MinIO-era HIGH:2. Evidence: `.planning/phases/220-ci-instrument-truth/220-diag/MOTO-PROOF.md`.

#### (c) Postures with no distinguishing detection

These hosts are indistinguishable in the findings from a generic RSA/untrusted-CA nginx host. They
may still be worth keeping as topology, but they do **not** demonstrate the capability their name
implies:

- `mh-edge-sha1` (10.80.0.13) — **moved out of this class by Phase 238.** Measured before it, it emitted only `untrusted CA`, `QV RSA key`, `legacy ciphers` (byte-identical to `mh-edge-chainbroken` and `mh-erp-frontend`);
  from Phase 238 its CA-issued SHA-1 leaf also raises HIGH `TLS certificate uses a weak signature hash` on both surfaces. Not re-measured here; ledger 261109-multihost-oracle-remeasure-39-targets.
- `mh-edge-chainbroken` (10.80.0.14) — **no broken-chain / missing-intermediate finding.**
- `mh-edge-legacy` (10.80.0.10) — intended "TLS 1.0/1.1 + weak ciphers", but emits only a LOW
  `legacy ciphers`; no protocol-version finding. (Legacy TLS *does* reach the score — `Legacy TLS
  versions present, -9` is a v3 driver — so this is another (b)-class split.)
- `mh-cache-session` (10.80.0.31) — **moved out of this class by Phase 265.** Measured before it,
  cleartext Redis yielded a MEDIUM handshake-blocked assessment, not a cleartext-broker finding
  (the previous oracle claimed "cleartext broker finding"; the count matched, the meaning did not).
  From Phase 265 (D-14), 6379 is in the multihost `ports_tls`, so the fingerprint stage's Redis
  `PING` gets a `+PONG` and the host yields one `REDIS-PLAIN` row with the cleartext-broker
  finding "Plaintext Redis listener (no auth)" (HIGH) and no handshake-blocked finding. The host
  stays in the broker scanner's host list (Phase 265 review WR-02), so the broker stage still
  probes its default broker ports (6380, Kafka, AMQP) and skips 6379. Not re-measured here; see
  Series 265 HUMAN-UAT.
- `mh-db-hr` (10.80.0.111) — MySQL plaintext yields `Unknown open service` (MEDIUM).
- `mh-app-crownjewel` (10.80.0.20) — the designated healthiest host emits findings **identical** to
  the three "legacy TLS" hosts. It is not distinguishable as the crown jewel from findings alone.

### Scan config

`multihost-scan-config.yaml` (mounted read-only at `/scan-config.yaml`). Two deliberate departures
from the repo-root `config.yaml`, both established by running it both ways:

1. **Targets are the 31 hosts as explicit `/32`s, not `10.80.0.0/24`.** A full sweep reported
   **257** hosts and **2572** findings — 254 phantom addresses at 10 INFO each, plus the Docker
   bridge gateway at `.1` surfacing a spurious CRITICAL. The `/32` list yields **400 findings
   across 37 hosts** (31 subnet targets + 6 connector pseudo-hosts), measured 2026-09-14.
2. **`ports_tls` is retargeted** to `[443,80,389,636,2222,3306,5432,6379,8080,9000,9001]` — 11
   ports, as the config file actually carries them. The repo default is tuned for the single-host
   lab's published ports and contains none of 389/636/5432/6379/9000, which is why the first run
   returned INFO-only for every non-TLS host.

`enable_kerberos` and `enable_dnssec` are explicitly **false**: this profile has no KDC and no
resolver, and a connector aimed at a host that cannot answer yields silence or a misleading finding.

**Reference:** `docker-compose.yml` `mh-*` services + the `labnet` network. Generalises the
`segmented-network` static-`ipv4_address` precedent (Phase 152, DISC-09/DISC-10).

---

## Profile: storage-s3

*S3-compatible server: moto (`motoserver/moto:5.2.3`, Apache-2.0) since Phase 220 D-01R, MinIO before. Renamed 2026-12 (Phase 282): the services were `minio` and `minio-seed` and the credentials `minioadmin`; they are now `s3`, `s3-seed`, `labaccess` and `labsecret`. `storage/s3-seed.py` (boto3) creates `encrypted-bucket` (SSE-S3) + `unencrypted-bucket` (no SSE) for STOR-01. MinIO's :9001 console is gone, so the profile publishes 29000 only.*

```bash
PROFILE_ARGS="--profile storage-s3" ./lab.sh up
```

| Port | Service | Provider | Expected protocol | Encryption Mode | Public Access | KMS Key | Versioning | Expected condition / tag | Notes |
|-----:|---------|----------|-------------------|-----------------|---------------|---------|------------|--------------------------|-------|
| 29000 | s3 (encrypted-bucket) | moto (S3 API) | S3 | SSE-S3 (AES256) | private | S3-managed | n/a | (no finding) → `protocol=S3, service_detail=S3/sse-s3` | aws_connector.py L257 |
| 29000 | s3 (unencrypted-bucket) | moto (S3 API) | S3 | none | private | none | n/a | `protocol=S3, service_detail=S3/unencrypted` (HIGH) | aws_connector.py L252,263,268 |

**Reference:** Scanner: `quirk/scanner/aws_connector.py`. Evidence keys: `dar_storage_unencrypted_count`, `dar_storage_aws_managed_count`, `dar_storage_unencrypted_ratio`. Detail in `labs/storage/expected_results.md`.

---

## Profile: vault

*Dedicated Vault dev server (vault-30, image 1.17) on 28200. Independent of the legacy `storage` profile's Vault on 20009. Seeds transit keys, PKI mount, and auth methods for VAULT-01/02/03.*

```bash
PROFILE_ARGS="--profile vault" ./lab.sh up
```

| Port | Service | Mount Type | Seal Type | Auto-Unseal | Expected condition / tag | Notes |
|-----:|---------|------------|-----------|-------------|--------------------------|-------|
| 28200 | vault-30 | transit/rsa-2048-classification | shamir | no | (no finding — exportable=false) → `protocol=VAULT, service_detail=transit/rsa-2048-classification` | vault_connector.py L155 |
| 28200 | vault-30 | transit/rsa-2048-exportable | shamir | no | `protocol=VAULT, service_detail=transit/rsa-2048-exportable` (MEDIUM) | exportable=true; vault_connector.py L158 |
| 28200 | vault-30 | PKI/pki | shamir | no | `protocol=VAULT, service_detail=PKI/pki` (HIGH) | RSA<4096 root CA; vault_connector.py L251 |
| 28200 | vault-30 | auth/token | shamir | no | `protocol=VAULT, service_detail=auth/token` (HIGH) | token auth enabled; vault_connector.py L352 |
| 28200 | vault-30 | auth/userpass | shamir | no | `protocol=VAULT, service_detail=auth/userpass` (MEDIUM) | userpass auth enabled; vault_connector.py L354 |

**Reference:** Scanner: `quirk/scanner/vault_connector.py`. Evidence: `dar_vault_weak_count` (HIGH-only per Phase 30 D-11). Detail in `labs/vault/expected_results.md`.

---

## Profile: email

*Postfix (SMTP / SMTPS / Submission) + Dovecot (IMAP / IMAPS / POP3 / POP3S) with weak RSA-2048 TLS, non-PFS suites, TLS 1.2 floor on Postfix. Dovecot negotiates TLS 1.3 by default but still accepts the RSA key-exchange suites on TLS 1.2, which the complete suite check (Phase 278) reports. Expected total through the whole pipeline on the standard ports: 7 HIGH (weak-cipher: 25/465/587/143/993/110/995) + 1 MEDIUM (STARTTLS-downgrade: 25) email findings; live-measured 2026-12-28 (Phase 278-09) and again 2026-12-30 (Phase 282, lab itself on the standard ports). Before Phase 278: 3 HIGH + 1 MEDIUM.*

**Scanning this profile (Phase 282, ORACLE-05).** The ports in the table below are the lab's defaults; a scan probes only 25, 465, 587, 143, 993, 110 and 995. Start the lab with the seven opt-in variables on loopback, after checking those ports are free (`lsof -nP -iTCP -sTCP:LISTEN`), then scan with `connectors.enable_email: true` and one open port in `scan.ports_tls`, here `[993]` (full config in `docs/chaos-lab.md` §3.18):

```bash
EMAIL_SMTP_HOST_PORT=127.0.0.1:25 EMAIL_SMTPS_HOST_PORT=127.0.0.1:465 \
EMAIL_SUBMISSION_HOST_PORT=127.0.0.1:587 EMAIL_IMAP_HOST_PORT=127.0.0.1:143 \
EMAIL_IMAPS_HOST_PORT=127.0.0.1:993 EMAIL_POP3_HOST_PORT=127.0.0.1:110 \
EMAIL_POP3S_HOST_PORT=127.0.0.1:995 PROFILE_ARGS="--profile email" ./lab.sh up
```

Measured 2026-12-30: the email findings are the 7 HIGH and 1 MEDIUM above. With `ports_tls: [993]` the generic TLS scanner also reports 993 once (HIGH self-signed certificate, MEDIUM RSA key, LOW legacy suites), so the whole scan totals 8 HIGH, 2 MEDIUM, 1 LOW. `openssl s_client` on 993 completes with both `-tls1_3` and `-tls1_2 -cipher AES128-SHA`, so the compose `OPENSSL_CONF` cap does not limit Dovecot to TLS 1.2. The socat forwarding of the 30xxx ports remains an alternative.

```bash
PROFILE_ARGS="--profile email" ./lab.sh up
```

`labs/email/certs/{postfix,dovecot}.{key,crt}` are generated automatically
by `lab.sh` on first `up` (D-12); no manual `make certs` step is required.

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 30025 | postfix-email (smtp) | SMTP-STARTTLS | `protocol=SMTP-STARTTLS, service_detail=SMTP-STARTTLS:25`; risk: "STARTTLS downgrade risk on SMTP" (MEDIUM, EMAIL-08) + "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09) | Container port 25 |
| 30465 | postfix-email (smtps) | SMTPS | `protocol=SMTPS, service_detail=SMTPS:465`; risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09) | Container port 465 |
| 30587 | postfix-email (submission) | SMTP-STARTTLS | `protocol=SMTP-STARTTLS, service_detail=SMTP-STARTTLS:587`; risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09) | Container port 587 |
| 30143 | dovecot-email (imap) | IMAP-STARTTLS | `protocol=IMAP-STARTTLS, service_detail=IMAP-STARTTLS:143`; `tls_suite_check=weak`, risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09; stored suite TLS 1.3, `TLS_RSA_WITH_AES_*_CBC_SHA` named) | Container port 143; TLS 1.3 default |
| 30993 | dovecot-email (imaps) | IMAPS | `protocol=IMAPS, service_detail=IMAPS:993`; `tls_suite_check=weak`, risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09; stored suite TLS 1.3, `TLS_RSA_WITH_AES_*_CBC_SHA` named) | Container port 993; TLS 1.3 default |
| 30110 | dovecot-email (pop3) | POP3-STARTTLS | `protocol=POP3-STARTTLS, service_detail=POP3-STARTTLS:110`; `tls_suite_check=weak`, risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09; stored suite TLS 1.3, `TLS_RSA_WITH_AES_*_CBC_SHA` named) | Container port 110; TLS 1.3 default |
| 30995 | dovecot-email (pop3s) | POP3S | `protocol=POP3S, service_detail=POP3S:995`; `tls_suite_check=weak`, risk: "Weak cipher suite on email TLS endpoint" (HIGH, EMAIL-09; stored suite TLS 1.3, `TLS_RSA_WITH_AES_*_CBC_SHA` named) | Container port 995; TLS 1.3 default |

**Reference:** Scanner: `quirk/scanner/email_scanner.py`. Risk titles from `risk_engine.evaluate_email_endpoints`. Detail + TLS 1.3 caveat in `labs/email/expected_results.md`.

**LAB-03 coverage note (D-01):** Port 30587 (Postfix submission / SMTP STARTTLS) satisfies
requirement LAB-03 ("smtp-starttls coverage"). The scanner emits
`protocol=SMTP-STARTTLS, service_detail=SMTP-STARTTLS:587` (HIGH, EMAIL-09) for this
port when the email profile is running. No standalone `smtp-starttls` service exists —
this coverage is intentional per decision D-01 (already-covered closure). Requirement
LAB-03 is closed as covered by the `email` profile.

**Phase 278-09 live measurement (2026-12-28).** The pipeline reaches only the standard mail ports, so the scan used own
containers of this lab's images on 127.0.0.1:25/465/587/143/993/110/995. Rows: Postfix TLSv1.2
`TLS_RSA_WITH_ARIA_256_GCM_SHA384` with 12 weak names, verdict `weak`; Dovecot TLSv1.3
`TLS_CHACHA20_POLY1305_SHA256`, verdict `weak`, names `TLS_RSA_WITH_AES_128_CBC_SHA`, `TLS_RSA_WITH_AES_256_CBC_SHA`.
A server fixed to TLS 1.2 ECDHE-AES-GCM plus TLS 1.3 gets verdict `clean` and the finding closes on 465, 993 and 995;
on 25, 587, 143 and 110 closure refused in 278-09 when `scan.ports_tls` also listed those ports (an `UNKNOWN` TLS-scanner
row beside the email row) and closed when it did not; since 278-09b (D-60) it closes with either list. Connections per port: 170 while a weak suite is found in the first step, 413
(Postfix) and 420 (Dovecot) for a clean server; the email phase took 1.1 to 2.5 s against its 240 s deadline. Details,
states and what was not run: `labs/email/expected_results.md`, "Live check of the suite check".

**Phase 265 email rules (D-01..D-09; not exercised by this lab):**
- **Server answers but does not offer STARTTLS** (no `STARTTLS` in the EHLO list, no `STARTTLS`
  in the IMAP CAPABILITY list, no `STLS` in the POP3 CAPA list, or EHLO rejected): the row is
  assessed with `tls_blocker_reason=STARTTLS_NOT_OFFERED`, an empty TLS version and **no**
  `scan_error`, and raises one HIGH "Mail service does not offer STARTTLS" on 25, 587, 143 or 110.
- **Port unreachable** (no route, network or host down, DNS failure): `tls_blocker_reason=UNREACHABLE`,
  counted as unanswered like a refused or timed-out port. It is never recorded as plaintext, adds no
  CBOM component and no Data in Motion row.
- **Email hosts:** the scanner probes the TLS-candidate hosts plus every other target host with an
  open scanned port. Target hosts with no open scanned port are named in one INFO "Email scanner did
  not probe some target hosts" (coverage gap; score- and confidence-neutral).
- **This lab exercises neither failure case:** every Postfix and Dovecot STARTTLS port (30025,
  30587, 30143, 30110) offers STARTTLS, and every port answers. The cases are covered by unit tests:
  `tests/test_email_starttls_not_offered_265.py::test_smtp_ehlo_without_starttls_is_not_offered`,
  `::test_imap_capability_without_starttls_is_not_offered`, `::test_pop3_capa_without_stls_is_not_offered`,
  `tests/test_email_starttls_not_offered_finding_265.py::test_scanner_produced_row_raises_one_high_on_both_surfaces`,
  `tests/test_email_unreachable_265.py::test_unreachable_errno_records_unreachable`,
  `::test_dns_failure_records_unreachable`, `::test_cbom_emits_no_component_for_unreachable_row`,
  `tests/test_email_host_derivation_265.py::test_three_host_fixture_probes_a_and_b_and_names_c` and
  `tests/test_email_hosts_not_probed_finding_265.py::test_report_carries_the_notice_once`.

---

## Profile: broker

*Kafka + RabbitMQ + Redis with intentional plaintext + weak-cipher TLS listeners. Expected total: 6 HIGH findings.*

```bash
PROFILE_ARGS="--profile broker" ./lab.sh up
```

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 29092 | kafka-broker (plaintext) | KAFKA-PLAIN | `protocol=KAFKA-PLAIN, service_detail=KAFKA-PLAIN:29092`; risk: "Plaintext Kafka listener detected" (HIGH, KAFKA-02); only when the port answers a Kafka ApiVersions request | broker_scanner.py `scan_one_kafka` / `_detect_kafka_plaintext` |
| 29093 | kafka-broker (TLS) | KAFKA-TLS | `protocol=KAFKA-TLS, service_detail=KAFKA-TLS:29093`; risk: "Weak cipher suite on broker TLS endpoint" (HIGH, KAFKA-01) | broker_scanner.py `scan_one_kafka` |
| 25672 | rabbitmq-broker (plaintext) | AMQP-PLAIN | `protocol=AMQP-PLAIN, service_detail=AMQP-PLAIN:25672`; risk: "Plaintext AMQP listener detected" (HIGH, RABBIT-02); only on a Connection.Start or AMQP protocol-header reply | broker_scanner.py `scan_one_rabbitmq` / `_detect_amqp_plaintext` |
| 25671 | rabbitmq-broker (TLS) | AMQPS | `protocol=AMQPS, service_detail=AMQPS:25671`; risk: "Weak cipher suite on broker TLS endpoint" (HIGH, RABBIT-01) | broker_scanner.py `scan_one_rabbitmq`; `TLS_RSA_WITH_AES_256_CBC_SHA` |
| 26379 | redis-broker (plaintext) | REDIS-PLAIN | `protocol=REDIS-PLAIN, service_detail=REDIS-PLAIN:26379:PONG`; risk: "Plaintext Redis listener (no auth)" (HIGH, REDIS-02) | broker_scanner.py `scan_one_redis` |
| 26380 | redis-broker (TLS) | REDIS-TLS | `protocol=REDIS-TLS, service_detail=REDIS-TLS:26380`; risk: "Weak cipher suite on broker TLS endpoint" (HIGH, REDIS-01) | broker_scanner.py `_probe_redis_tls`; `TLS_RSA_WITH_AES_128_CBC_SHA` |

**Reference:** Scanner: `quirk/scanner/broker_scanner.py`. Finding titles from `quirk/engine/findings_evaluator.py` (copied verbatim). Detail in `labs/broker/expected_results.md`. Expected total: 6 HIGH.

**Measured 2026-12-08 (Phase 257 A-02 / SCORE-26 / SCORE-27):** with `connectors.broker_targets` set to the six ports, the scan gives exactly the six HIGH findings above, one per port. The Kafka service mounts `labs/broker/kafka/server.properties` at `/mnt/shared/config/server.properties`, the only path `apache/kafka` reads a mounted config from; the old `/etc/kafka/server.properties` mount was ignored, so 29092/29093 had no listener and the 29092 row came from Docker's port proxy. Plaintext Kafka now needs an ApiVersions reply and plaintext AMQP a Connection.Start or protocol-header reply, so no TLS or Redis port carries a plaintext Kafka or AMQP finding. Live 2026-12-28 (Phase 277-07, HEAD dccaf2b1): the 25671 and 26380 weak-cipher rows are stored as `AMQPS` and `REDIS-TLS`, 29093 as `KAFKA-TLS`, with `sslyze_fallback` empty on all four TLS broker rows (including 39380); the label comes from the family that answered on the port. The Redis rows keep RSA key-exchange suites by IANA name (`TLS_RSA_WITH_AES_128_CBC_SHA`).

**Phase 278-09 live measurement (2026-12-28, `tls_enum_mode: deep`).** The three TLS broker rows carry the complete suite
check: 29093 and 26380 `tls_suite_check=weak` with `TLS_RSA_WITH_AES_128_CBC_SHA`, `TLS_RSA_WITH_AES_256_CBC_SHA`; 25671
`weak` with `TLS_RSA_WITH_3DES_EDE_CBC_SHA` added. The HIGH "Weak cipher suite on broker TLS endpoint" names them. Redis
26380 with TLS 1.3 added and the weak suites kept (run-time `CONFIG SET`) keeps the HIGH; with ECDHE-GCM suites only it
is `clean` and the HIGH closes, while 25671 and 29093 stay open. Broker phase 230.1 s (base tree 230.1 s). Details:
`labs/broker/expected_results.md`.

**Key ownership on native Linux:** `redis-broker` installs its own `redis:redis` 0600 copy of the key. `kafka-broker`
(uid 1000) and `rabbitmq-broker` (uid 999) read the host key directly, so `lab.sh` keeps `labs/broker/certs/kafka.key`
and `rabbitmq.key` at 0644 (throwaway, gitignored lab keys) and corrects an older 0640 or 0600 key on every run. Measured
2026-12-30 with keys owned 1001:1001: both exit at start with the key at 0640; both are healthy and complete a TLS
handshake at 0644.

**Idempotency contract (Phase 82-02 / CHAOS-02 / DEF-999.83-B):** `rabbitmq-broker` is idempotent across `./lab.sh down && PROFILE_ARGS="--profile broker" ./lab.sh up` cycles. The Erlang cookie is set deterministically via the `RABBITMQ_ERLANG_COOKIE` env var on the service (lab-only value, not a secret; no `.erlang.cookie` bind-mount exists that could override it). Second-cycle bring-up must reach `Up (healthy)` with no "Connection attempt from disallowed node" or "Cookie file ... must be accessible by owner only" lines in `docker logs chaoslab-rabbitmq-broker-1`. The `[warning] Overriding Erlang cookie using the value set in the environment` log line is expected and confirms the env-var is in effect. Image pinned to `rabbitmq:3.13.7-management` (3.12.x reached EOL 2024-06-26).

---

## Profile: tls-cert-defects

*Phase 46 / TLS-FIND-07. Single-profile target exercising all four cert-defect finding classes (TLS-FIND-01..05) end-to-end. Existing `tls-expired` (port 9443) and `tls-selfsigned` (port 10443) profiles remain unchanged for back-compat — this profile lives on a dedicated port range (13444-13447) so both can coexist.*

```bash
PROFILE_ARGS="--profile tls-cert-defects" ./lab.sh up
```

| Port | Service | Cert source | Expected scanner finding | Severity | Requirement |
|-----:|---------|-------------|--------------------------|----------|-------------|
| 13444 | tls-cert-expired      | `certs/expired.crt` (already past `not_after`) | "TLS certificate expired" | CRITICAL | TLS-FIND-01 |
| 13445 | tls-cert-selfsigned   | `certs/selfsigned.crt` (issuer == subject) | "TLS certificate is self-signed" | HIGH | TLS-FIND-02 |
| 13446 | tls-cert-untrusted-ca | `certs/scenarios/untrusted-ca/leaf.crt` (RSA-2048 leaf signed by `scenario-root` CA, NOT in system trust store) | "TLS certificate issued by untrusted CA" | MEDIUM | TLS-FIND-03 |
| 13447 | tls-cert-rsa1024      | `certs/scenarios/rsa1024/leaf.crt` (RSA-1024 weak key, OpenSSL legacy provider) | "Undersized RSA key" | HIGH | TLS-FIND-04 |

**Live-fire smoke command:**

```bash
echo localhost > targets.txt
# Ports 13444-13447 come from config, not the targets file (targets.py's
# RFC-1123 hostname validator rejects host:port tokens). Set
# scan.ports_tls: [13444, 13445, 13446, 13447] in config.yaml.
quirk --targets-file targets.txt --config config.yaml
```

Reports are written to the config's `output.directory` (there is no output flag on the scan command).

**Expected:** 4 distinct findings, severities CRITICAL / HIGH / MEDIUM / HIGH, no untrusted-CA finding emitted on the self-signed endpoint (D-04 mutual exclusivity), no rollup (D-02 — one finding per defect class).

**Notes**
- The untrusted-CA leaf is RSA-2048 — strong key — so the untrusted-CA finding is isolated from the RSA-1024 finding (no double-fire on port 13446).
- `tls-cert-rsa1024` requires `OPENSSL_CONF=/etc/nginx/openssl-legacy.cnf` (Pitfall 3) — modern OpenSSL 3 refuses RSA-1024 without the legacy provider.
- `lab.sh` auto-discovers this profile via `_derive_all_profiles()` reading docker-compose.yml at runtime — no manual `ALL_PROFILES` edit was needed.

**Reference:** Risk-engine branches in `quirk/engine/risk_engine.py:343–423`. Certs are generated at bring-up by `scripts/gen_lab_certs.sh` (the untrusted-CA scenario); none is committed.

---

## Profile: smime

*OpenLDAP seeded with three users carrying `userSMIMECertificate` attributes — exercises weak-signing, weak-key, and SAFE paths. Plain LDAP on host port **38900 only** (LDAPS deferred per D-79-R9 to a Phase 82 follow-up).*

> **Image:** `bitnamilegacy/openldap:2.6.10-debian-12-r4` (parity with the `ldaps` profile after the 2026-05-15 macOS bind-mount migration; supersedes 79-CONTEXT's osixia:1.5.0 pin per D-79-UPDATE).
>
> **LDIF attribute syntax:** `userSMIMECertificate::` (RFC 2798 base64, no `;binary` suboption). The `userSMIMECertificate` attribute (OID 2.16.840.1.113730.3.1.40) uses SYNTAX 1.3.6.1.4.1.1466.115.121.1.5 (Binary), which already carries octets directly — OpenLDAP rejects `userSMIMECertificate;binary` with "option binary not supported with type". Phase 79-01 deviation, captured in `smime/certs/regen.sh`.

```bash
PROFILE_ARGS="--profile smime" ./lab.sh up
```

| User DN | Certificate | Expected Finding | Severity |
|---|---|---|---|
| uid=alice,ou=people,dc=quirk,dc=lab | RSA-1024 / SHA-1   | `S/MIME certificate uses a weak signature hash` (one finding per certificate, by primary reason) | HIGH |
| uid=bob,ou=people,dc=quirk,dc=lab   | RSA-1024 / SHA-256 | `S/MIME certificate uses undersized RSA key` | HIGH |
| uid=carol,ou=people,dc=quirk,dc=lab | RSA-2048 / SHA-256 | (none — SAFE)                  | —    |

**Scanner validation command:** S/MIME LDAP discovery is config-driven — there
is no `--smime-target` / `--smime-base` flag. Set
`connectors.enable_smime: true`, `connectors.smime_targets` and
`connectors.smime_search_base` in `config.yaml` (a fragment, not a whole config):
```yaml
connectors:
  enable_smime: true
  smime_targets:
    - ldap://localhost:38900
  smime_search_base: dc=quirk,dc=lab
```
```
docker compose --profile smime up -d && sleep 10
quirk --config config.yaml
```

**Expected:** SMIME scanner records **2 endpoint rows rated HIGH** (alice, bob) and **no row for carol**. Since Phase 256 each row is one HIGH finding on both surfaces (the report and `findings-*.json`, and the dashboard Findings and Identity pages), from the shared identity evaluator; the finding names the user's distinguished name (sanitised), which appears in client deliverables. Measured live 2026-12-30 (Phase 282, `282-evidence/08-smime.txt`): alice HIGH "S/MIME certificate uses a weak signature hash" (sha1, RSA-1024), bob HIGH "S/MIME certificate uses undersized RSA key" (RSA-1024, sha256 signature), carol no row. A config that also lists 38900 in `ports_tls` gets one extra INFO "Informational protocol observation" from the TLS probe of the plaintext LDAP port. The rows count toward the Identity scoring domain and appear in the CBOM. **No IMAP traffic, no mailbox access** (privacy invariant, enforced by SMIME-08 AST gate in Plan 79-04). Idempotent — re-running `PROFILE_ARGS="--profile smime" ./lab.sh up` must not produce duplicate LDIF entries; the seed sidecar uses `ldapadd -c` and explicitly swallows exit code 68 (`LDAP_ALREADY_EXISTS`) on subsequent runs.

**Ports:** `38900/tcp` (LDAP) — chosen to avoid 636 (`ldaps` profile) and 389 (`kerberos`/samba-DC profile). LDAPS (38901) intentionally **not** exposed in Phase 79; deferred to Phase 82.

**Cert fixtures:** Pre-built DER blobs committed under `quantum-chaos-enterprise-lab/smime/certs/{alice,bob,carol}.der` — regenerated via `regen.sh` (developer tool only, not runtime). 100-year validity window so all three certs are non-expired; the expiry path is exercised by unit-test mocks in Plan 79-04, not by lab fixtures.

**Reference:** `quirk/db.py::_IDENTITY_COLUMNS` (column `smime_scan_json`), compose blocks `smime-openldap` + `smime-seed` (profile `smime`).

---

## Profile: adcs

*OpenLDAP seeded with a deliberately misconfigured AD CS Configuration partition — three certificate templates (one ESC1-category, one ESC4-category, one safe baseline) plus one RSA-1024 / SHA-1 CA signing cert fixture. Plain LDAP on host port **38910 only** (LDAPS deferred per Phase 80 CONTEXT, matching smime D-79-R9). Authenticated SIMPLE bind supported for real-AD parity; anonymous bind is permitted inside the chaos lab.*

> **Image:** `bitnamilegacy/openldap:2.6.10-debian-12-r4` (parity with the `smime` and `ldaps` profiles).
>
> **Schema-load path:** Bitnami-native `LDAP_CUSTOM_SCHEMA_DIR=/schemas` env hook (Plan 80-01 deviation Rule 1, 2026-05-16). The plan's PRIMARY (`ldapadd cn=config` from seed sidecar) returned `Insufficient access (50)` and the D-80-R7 Dockerfile fallback was not auto-loaded by Bitnami's entrypoint; the env-hook activates `slapadd` during initial offline setup, which is the only window cn=config accepts new schemas. `LDAP_EXTRA_SCHEMAS=...,msuser` is also set so the AD-compatible attribute types (`cACertificate`, `nTSecurityDescriptor`, `dNSHostName`, `pKIExtendedKeyUsage`, `pKIKeyUsage`) load before the msPKI overlay's structural classes reference them.
>
> **OID arc:** The msPKI overlay uses a private QU.I.R.K. arc `1.3.6.1.4.1.99999.80.*` because Microsoft's real `1.2.840.113556.1.4.20XX` range collides with the bundled `msuser` schema. The scanner keys off attribute NAMES (not OIDs), so this is functionally equivalent.

```bash
PROFILE_ARGS="--profile adcs" ./lab.sh up
```

| Object | Class | Key attribute | Expected Finding | Severity | Counter |
|---|---|---|---|---|---|
| `CN=QuirkLabCA,CN=Enrollment Services,...` | `pKIEnrollmentService` | `cACertificate;binary::` RSA-1024 SHA-1 | `AD CS CA certificate uses a weak signature hash` | HIGH | `identity_adcs_weak_signing_count` |
| `CN=BadTemplate-ESC1,CN=Certificate Templates,...` | `pKICertificateTemplate` | `msPKI-Certificate-Name-Flag: 1` (ENROLLEE_SUPPLIES_SUBJECT) + client-auth EKU + `msPKI-RA-Signature: 0` | `AD CS certificate template allows ESC1 escalation` | HIGH | `identity_adcs_weak_template_count` |
| `CN=BadTemplate-ESC4,CN=Certificate Templates,...` | `pKICertificateTemplate` | `nTSecurityDescriptor` present (not parsed) | ESC4 coverage gap (scanner row `coverage-gap\|ESC4`; part of the one INFO `AD CS escalation checks not observable over LDAP`) | INFO | `identity_adcs_coverage_gap_count` |
| `CN=SafeTemplate,CN=Certificate Templates,...` | `pKICertificateTemplate` | benign defaults, email-protection EKU only | (none — SAFE) | — | — |
| ESC5 / ESC7 / ESC8 classes | non-LDAP-observable | (no LDAP attribute) | coverage gap (one scanner row per class; same single INFO finding) | INFO | `identity_adcs_coverage_gap_count` |

**Scanner validation command:** AD CS discovery is config-driven — there is no `--adcs-target` /
`--adcs-base` CLI flag. `quirk/config.py`'s `ConnectorsCfg` declares `enable_adcs`, `adcs_targets`
and `adcs_search_base` (added in Phase 184.2; before that the scanner was unreachable end-to-end).
It needs the `[adcs]` extra (also part of `[all]`). Add this fragment to the scan config:
```yaml
connectors:
  enable_adcs: true
  adcs_targets:
    - ldap://localhost:38910
  adcs_search_base: dc=quirk,dc=lab
```
```bash
docker compose --profile adcs up -d && sleep 12
quirk --config config.yaml
```

**Expected (live run of 2026-12-27, Phase 276; evidence `276-evidence/live-lab/findings-summary.txt`, report list equal to the dashboard list):** the ADCS scanner returns exactly these three findings on `localhost` port 38910, and nothing else for the target:

| Severity | Title | Names |
|----------|-------|-------|
| HIGH | `AD CS CA certificate uses a weak signature hash` | QuirkLabCA, signed with `sha1` (one finding per CA, by primary reason; the RSA-1024 key is the same row) |
| HIGH | `AD CS certificate template allows ESC1 escalation` | BadTemplate-ESC1 |
| INFO | `AD CS escalation checks not observable over LDAP` | ESC4, ESC5, ESC7, ESC8 (one finding per host and port) |

Nothing comes from SafeTemplate. The scanner still records one LOW `coverage-gap` endpoint row per class; the INFO gap counts in the Identity score. These are findings on both surfaces (the report and `findings-*.json`, and the dashboard Findings and Identity pages) from the shared identity evaluator. The rows count toward the Identity scoring domain and appear in the CBOM. **No certificate enrollment, no CSR generation, no LDAP modify/add/delete operations** (privacy invariant, enforced by `tests/test_adcs_no_writes.py` + `tests/test_adcs_ast_gate.py` per ADCS-09). Idempotent — re-running `PROFILE_ARGS="--profile adcs" ./lab.sh up` must not error; the seed sidecar uses `ldapadd -c` and explicitly swallows exit code 68 (`LDAP_ALREADY_EXISTS`).

**Two fixtures are deliberate (D-18).** The lab directory is OpenLDAP with a trimmed msPKI schema, not Active Directory. It returns the CA certificate as the attribute `cACertificate;binary` (the LDAP binary option) and its schema has no `msPKI-Minimal-Key-Size`. The scanner reads the certificate through the option and reads nothing it lacks, so the weak CA and ESC1 are found and no check is reported as lost. **If a run here ever shows `AD CS checks not completed`, that is a regression in the scanner, not a lab state.**

**Ports:** `38910/tcp` (LDAP) — chosen to avoid 38900 (`smime` profile), 636 (`ldaps`), and 389 (`kerberos`). LDAPS intentionally **not** exposed in Phase 80; deferred to a Phase 82 follow-up.

**Fixtures:** Pre-built DER blob committed at `quantum-chaos-enterprise-lab/adcs/certs/ca-weak.der` (RSA-1024, SHA-1, 100-year validity window so it's non-expired; expiry-path detection is exercised by unit-test mocks in Plan 80-04, not by lab fixtures). LDIFs at `adcs/ldif/{00-base,10-ca,20-templates}.ldif`. Regenerate the weak CA via `adcs/certs/regen.sh` (developer tool only, not runtime). D-80-R7 Dockerfile fallback shipped at `adcs/Dockerfile` (preserved per the plan's "ship both branches" contract; not currently active).

**Reference:** `quirk/db.py::_IDENTITY_COLUMNS` (column `adcs_scan_json`), compose blocks `adcs-openldap` + `adcs-seed` (profile `adcs`).

---

## Phase 82 Closure (Chaos Lab Fidelity)

Wave-2 closure summary for Phase 82 — recorded here so the oracle remains the
single source of truth for chaos-lab state across version bumps.

- **CHAOS-01** — `ldaps` profile migrated to `bitnamilegacy/openldap:2.6.10-debian-12-r4`; clean bring-up on macOS Docker Desktop with no chown / Read-only-file-system errors; verified Plan 82-01 (commit `be425f8`).
- **CHAOS-02** — `rabbitmq-broker` pinned to `rabbitmq:3.13.7-management`; `RABBITMQ_ERLANG_COOKIE` deterministic env var; survives `lab.sh down/up` cycles with no Erlang cookie-mismatch log lines; verified Plan 82-02 (commit `e725276`).
- **CHAOS-03** — `gitea` source seed short-circuits when sentinel repo `labadmin/crypto-antipatterns-python` is already present; re-runs exit `0` with no HTTP 409s; verified Plan 82-03 (commit `fdded8e`).
- **CHAOS-04** — Per-profile re-up regression test at `tests/test_chaos_lab_idempotency.py` discovers every profile via `docker compose config --profiles` and runs `./lab.sh up` twice per profile (one parametrized test per profile); marked `@pytest.mark.slow` and skipped cleanly when Docker is unreachable.
- **CHAOS-05** — Image-pin CI gate at `tests/test_chaos_lab_image_pinning.py` (runs in default suite; pure `yaml.safe_load` parse); `lab.sh _validate_pinned_tags()` early-exit installed at the top of both `up)` and `all)` cases so adding `:latest` or a bare-image entry fails before any container is created.
- **CHAOS-06** — `_derive_all_profiles()` enumerates 20 profiles including `smime` and `adcs`; oracle sections for both new profiles present above (Plan 79 + Plan 80 delivered, Plan 82-04 confirmed parity); README Profile Summary table has rows for both with their respective ports (38900, 38910) and links into this oracle.

---

## Profile: postgres-tls

*Phase 89 / LAB-01. PostgreSQL with intentionally weak TLS — RSA key-exchange ciphers (no PFS),
TLS 1.2 only — on host port **39432**.*

**Corrected 2026-10-13 (Phase 224).** This section used to expect an sslyze
`ProtocolWithOpportunisticTlsEnum.POSTGRES` probe producing `protocol=POSTGRES-TLS` rows and the findings
"Weak cipher suite on database TLS endpoint" (HIGH) and "RSA-2048 certificate" (MEDIUM). None of that exists:
the only sslyze STARTTLS use in QUIRK is the email scanner (`quirk/scanner/email_scanner.py:83-86`), no code
emits `POSTGRES-TLS`, and neither finding title appears anywhere in `quirk/`. A plain TLS handshake on 39432
also fails, because PostgreSQL requires its SSLRequest negotiation before TLS.

**What QUIRK actually observes** is through the DB connector (`quirk/scanner/db_connector.py`), which needs
`connectors.enable_db: true`, `connectors.pg_targets: ["127.0.0.1:39432"]` and credentials
(`pg_scanner_user: chaos`, `pg_scanner_password: chaos`; the lab user is the container superuser, so the
`pg_read_all_stats` privilege check passes). The connector records **SSL posture only — no protocol version,
cipher suite or certificate**, so the weak ciphers and RSA key exchange this profile configures are not
visible to QUIRK.

```bash
PROFILE_ARGS="--profile postgres-tls" ./lab.sh up
```

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 39432 | postgres-tls (DB connector) | POSTGRESQL | `service_detail=PostgreSQL/plaintext-connections-allowed (1 non-SSL)`, severity HIGH, on the endpoint row (measured 2026-12-30, `282-evidence/02-pg-after.txt`); it is not in the findings JSON, and the dashboard view is unchecked | The server accepts plaintext sessions (the image's default `pg_hba.conf` applies) and the connector connects with `sslmode="disable"` (`db_connector.py:145`), so any session it opens proves it: the row is true, not a scanner false positive. `ssl = on`, so the `PostgreSQL/ssl-off` branch is not taken. The count is the non-SSL backends in `pg_stat_ssl` at scan time; the scan's own session is one, and the healthcheck's brief local-socket session (every 10 s) can add another. The connector records SSL posture only, so the weak suites and the certificate are not observed |

**Weak TLS knobs (`labs/postgres-tls/postgresql.conf`):**
- `ssl_ciphers = 'AES128-SHA:AES256-SHA'` — RSA key exchange, no forward secrecy
- `ssl_min_protocol_version = 'TLSv1.2'` / `ssl_max_protocol_version = 'TLSv1.2'` — TLS 1.2 only
- RSA-2048 self-signed certificate (`CN=postgres-tls.chaos.local`)

**Cert note:** The host key is 0600 and is mounted at `/staging/postgres-tls.key`. The container installs its
own copy at `/var/lib/postgresql/postgres-tls.key` as `postgres:postgres` mode 0600 before the server starts, so it
works on Docker Desktop and native Linux whatever the host uid.

**Health:** the service reports healthy only when database `chaos` answers a query (`psql -U chaos -d chaos`), not
merely when the postmaster accepts connections. A postgres-tls left unhealthy by a half-initialised
database is replaced by `./lab.sh down`, then `PROFILE_ARGS="--profile postgres-tls" ./lab.sh up`: its data is in an
anonymous volume, so the new container gets an empty one and the named lab volumes stay (live 2026-12-30: database
`chaos` dropped, unhealthy across a container restart, healthy again after `down` and `up`).

**Reference:** Scanner: DB connector, `quirk/scanner/db_connector.py`. Config: `labs/postgres-tls/postgresql.conf`. Requirement: LAB-01.

**Corrected 2026-12-30 (Phase 282 D-05).** The table row used to offer `PostgreSQL/ssl-enforced` as the first outcome. A live scan returns the plaintext row, and `ssl-enforced` would need a server that refuses plaintext, which this fixture is not. The unused `pg_hba.conf` mount (its rules were `hostssl` only and the image never read the file) is gone.

---

## Profile: redis-tls

*Phase 89 / LAB-02. Standalone Redis with intentionally weak TLS — RSA key-exchange
ciphers (`AES128-SHA`, `AES256-SHA`; the pinned image offers no 3DES), TLS 1.2 only. Separate from the `broker` profile. Scanner probe:
`broker_scanner.py scan_redis_targets()` on host port **39380** (TLS) + **39379** (plaintext).
Expected total: 2 HIGH findings.*

```bash
PROFILE_ARGS="--profile redis-tls" ./lab.sh up
```

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 39380 | redis-tls (TLS port) | REDIS-TLS | `protocol=REDIS-TLS, service_detail=REDIS-TLS:39380`; risk: "Weak cipher suite on broker TLS endpoint" (HIGH, REDIS-01) | RSA-KX, no PFS; `TLS_RSA_WITH_AES_128_CBC_SHA` stored, `tls_suite_check=weak` with both AES suites (live 2026-12-28 and 2026-12-30); the conf lists only `AES128-SHA:AES256-SHA` |
| 39379 | redis-tls (plaintext port) | REDIS-PLAIN | `protocol=REDIS-PLAIN, service_detail=REDIS-PLAIN:39379:PONG`; risk: "Plaintext Redis listener (no auth)" (HIGH, REDIS-02) | broker_scanner.py `scan_one_redis` |

**Weak TLS knobs (`labs/redis-tls/redis.conf` — mirrors `labs/broker/redis/redis.conf`):**
- `tls-ciphers "AES128-SHA:AES256-SHA"` — RSA key exchange. Phase 282 (ORACLE-04) removed `DES-CBC3-SHA`, which `redis:7.4.1-alpine` never offered (it refuses to start with that suite alone, `282-evidence/02-redis-ciphers.txt`)
- `tls-protocols "TLSv1.2"` — TLS 1.2 only
- `tls-auth-clients no` — no client certificate required
- Both plaintext port 6379 and TLS port 6380 exposed

**Cert note:** The host key is mounted at `/staging/redis-tls.key`. The container installs its own copy at
`/etc/redis/certs/redis-tls.key` as `redis:redis` mode 0600 before the server starts, so it works on Docker Desktop
and native Linux whatever the host uid. `redis-broker` does the same.

**Note:** The `broker` profile's `redis-broker` service is separate. This is a standalone
profile providing an isolated Redis-TLS target (D-02).

**Reference:** Scanner: `quirk/scanner/broker_scanner.py`. Config: `labs/redis-tls/redis.conf`. Requirement: LAB-02.

---

## Profile: kafka-tls

*Phase 89 / LAB-04. Standalone Kafka (apache/kafka:3.9.0) with intentionally weak TLS — RSA
key-exchange ciphers, TLS 1.2 only. KRaft mode. Scanner probe:
`broker_scanner.py scan_kafka_targets()` on host port **39092** (PLAINTEXT) and **39093** (TLS).
Expected total: 2 HIGH findings from the broker probe; 3 more (HIGH, MEDIUM, LOW) when 39093 is also
in `scan.ports_tls`.*

**Corrected 2026-12-30 (Phase 282 ORACLE-01).** Until this date the broker ran on the image's default
config: compose mounted `server.properties` at `/etc/kafka/`, a path the image never reads, so the broker listened in
plaintext only and port 39093 answered no TLS handshake. A scan before the fix (`282-evidence/02-kafka-before.txt`)
returned `KAFKA-PLAIN` for both ports and no TLS row. The config now mounts at
`/mnt/shared/config/server.properties`, uses the `DirectoryConfigProvider` for the PEM files, and sets the
controller map to `CONTROLLER:PLAINTEXT` with a `PLAINTEXT` inter-broker listener, as the `broker` profile's twin does.
The healthcheck probes the TLS listener, so a config that is ignored again turns the service unhealthy.

```bash
PROFILE_ARGS="--profile kafka-tls" ./lab.sh up
```

Measured 2026-12-30 with `connectors.enable_broker: true`, `broker_targets: [localhost:39092, localhost:39093]` and
`scan.ports_tls: [39093]` (`282-evidence/02-kafka-after.txt`):

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 39092 | kafka-tls (PLAINTEXT) | KAFKA-PLAIN | `protocol=KAFKA-PLAIN, service_detail=KAFKA-PLAIN:39092`; risk: "Plaintext Kafka listener detected" (HIGH) | broker_scanner.py `scan_one_kafka` / `_detect_kafka_plaintext` |
| 39093 | kafka-tls (SSL) | KAFKA-TLS | `protocol=KAFKA-TLS, service_detail=KAFKA-TLS:39093`, `tls_suite_check=weak`, cipher `TLS_RSA_WITH_AES_128_CBC_SHA`; risk: "Weak cipher suite on broker TLS endpoint" (HIGH) | Accepted: TLS_RSA_WITH_AES_128_CBC_SHA, TLS_RSA_WITH_AES_256_CBC_SHA (RSA-KX, no PFS) |
| 39093 | kafka-tls (generic TLS row) | TLS | host `127.0.0.1`; only when `scan.ports_tls` lists 39093: "TLS certificate is self-signed" (HIGH), "TLS certificate uses quantum-vulnerable RSA key" (MEDIUM), "Legacy TLS cipher suites accepted" (LOW) | Self-signed RSA-2048 cert CN=kafka-tls.chaos.local; TLSv1.2 only |

The MEDIUM RSA finding sits on the generic `TLS` row, not on the `KAFKA-TLS` row. Without `ports_tls` the scan returns
the first two rows (2 HIGH).

**Weak TLS knobs (`labs/kafka-tls/server.properties`):**
- `ssl.cipher.suites=TLS_RSA_WITH_AES_128_CBC_SHA,TLS_RSA_WITH_AES_256_CBC_SHA` — RSA key exchange, no PFS
- `ssl.enabled.protocols=TLSv1.2` — TLS 1.2 only
- `ssl.keystore.type=PEM` — PEM keystore (separate crt + key files, read through `DirectoryConfigProvider`)
- Both PLAINTEXT listener (9092) and SSL listener (9093) active

**Healthcheck note:** `echo | openssl s_client -connect localhost:9093`. It exits 0 on the TLS listener and 1 on the
plaintext one (measured inside the container, `282-evidence/02-kafka-healthcheck-proof.txt`: port 9093 exit 0, port 9092 exit 1).

**Image:** `apache/kafka:3.9.0` (the `broker` profile's `kafka-broker` service is a separate service).

**Reference:** Scanner: `quirk/scanner/broker_scanner.py`. Config: `labs/kafka-tls/server.properties`. Requirement: LAB-04.

---

## Profile: grpc-tls

*Phase 89 / LAB-05. Minimal Go gRPC server (grpc-go) with a self-signed RSA-2048 certificate.
grpc-go automatically advertises ALPN `h2` via `NextProtos: ["h2"]` in the TLS config. Direct
TLS on port 443 (no STARTTLS). Scanner probe: sslyze `CERTIFICATE_INFO` + `TLS_1_2_CIPHER_SUITES`
+ `TLS_1_3_CIPHER_SUITES` on host port **39443**.*

```bash
PROFILE_ARGS="--profile grpc-tls" ./lab.sh up
```

`labs/grpc-tls/certs/grpc-tls.{key,crt}` are generated automatically by
`lab.sh` on first `up` (D-13); no manual `make certs` step is required.

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 39443 | grpc-tls | TLS direct | `cert_subject=CN=grpc-tls.chaos.local, key_size=2048`; risk: "RSA-2048 certificate (quantum-vulnerable)" (MEDIUM, TLS-02) | sslyze CERTIFICATE_INFO |
| 39443 | grpc-tls | TLS direct, self-signed | risk: "TLS certificate is self-signed" (HIGH); subject and issuer are both `CN=grpc-tls.chaos.local` | Measured 2026-12-30 (Phase 282, `282-evidence/08-grpc.txt`): the scan gives this HIGH and the MEDIUM RSA row above, and no other finding |
| 39443 | grpc-tls | TLS 1.2 ciphers | `accepted_ciphers=[TLS_ECDHE_RSA_WITH_CHACHA20_POLY1305_SHA256, TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384, TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256]` — Go TLS defaults (ECDHE-RSA, forward secrecy) | Informational — no HIGH weak-cipher finding (Go's TLS 1.2 defaults are modern) |
| 39443 | grpc-tls | TLS 1.3 ciphers | `accepted_ciphers=[TLS_CHACHA20_POLY1305_SHA256, TLS_AES_256_GCM_SHA384, TLS_AES_128_GCM_SHA256]` | Informational |
| 39443 | grpc-tls | TLS 1.3 key-exchange group | `negotiated_group=X25519MLKEM768`; second endpoint row `cipher_suite="X25519MLKEM768"`, `service_detail="pqc-hybrid-detected\|group=X25519MLKEM768"` (host OpenSSL >= 3.5 required; `capability_ok=True`). Evidence counter `pqc_hybrid_endpoint_count = 1`; CBOM gains an `X25519MLKEM768` cryptographic-asset component | Informational — a PQC-hybrid positive, no new finding (finding list unchanged: self-signed HIGH + RSA-2048 MEDIUM) |

**D-03 empirical result (confirmed at execution time, Phase 89 Plan 03):**
sslyze successfully negotiates the TLS handshake against the grpc-go server despite
the server advertising ALPN `h2` only. `scan_status=ServerScanStatusEnum.COMPLETED`.
The ALPN constraint does NOT prevent sslyze cipher/cert enumeration at the TLS record
layer. The openssl s_client fallback (D-03) was NOT needed.

**Expected findings summary:**
- Self-signed certificate — HIGH (measured 2026-12-30, Phase 282)
- RSA-2048 cert (quantum-vulnerable) — MEDIUM (TLS-02)
- TLS cipher suites — informational (Go TLS defaults are ECDHE-RSA + PFS; no HIGH finding)
- PQC-hybrid key exchange detected (`X25519MLKEM768`, `pqc_hybrid_endpoint_count = 1`) — measured with QUIRK against the rebuilt image on 2026-11-04 (before the bump, the pre-bump Go 1.23 build negotiated plain `X25519` and `pqc_hybrid_endpoint_count = 0`)

**Weak TLS profile note:** The grpc-tls service uses Go's default `tls.Config` — TLS 1.2+
with ECDHE-RSA cipher suites. The hybrid ML-KEM key exchange (`X25519MLKEM768`) is a Go
default from Go 1.24 on; Go keys that default (GODEBUG `tlsmlkem`) to the `go` directive of the
main module (`labs/grpc-tls/go.mod`, now `go 1.26.0`), so it is the go.mod directive together
with the Go 1.26 builder that determines it. The intentional weakness is the RSA-2048 key size (D-02
quantum-vulnerable MEDIUM finding). There is no deliberately weak cipher config (unlike
redis-tls / kafka-tls which force RSA-KX AES-CBC ciphers).

**ALPN h2 note:** grpc-go sets `NextProtos: ["h2"]` automatically. sslyze does not have an
ALPN ScanCommand but completes the TLS handshake and produces full cipher/cert findings.

**Reference:** Scanner: sslyze direct TLS on port 39443. Lab image: built from
`labs/grpc-tls/Dockerfile` (FROM golang:1.26-alpine, grpc-go v1.86.0, `go 1.26.0`). Config: `labs/grpc-tls/main.go`.
Requirement: LAB-05.

**Version and alert record (checked 2026-12-31, Phase 282):** `labs/grpc-tls/go.mod` pins `google.golang.org/grpc v1.86.0` and `go 1.26.0`, the latest gRPC release on that date; `tests/test_lab_text_drift_282.py` compares this text with go.mod. A read-only `gh api` query for Dependabot alerts on `labs/grpc-tls` listed nine alerts (grpc and `golang.org/x/net`), all `fixed` (`282-evidence/08-grpc-alerts.txt`). The service was rebuilt from that go.mod with `lab.sh up --build` and scanned once with the result above. The compiled `labs/grpc-tls/grpc-tls` binary in the source tree is an operator build, not a lab input, and is gitignored.

---

## Profile: oqs-nginx

*Phase 90 / PQC-01. Digest-pinned `openquantumsafe/nginx` container serving TLS 1.3 with the
X25519MLKEM768 (NIST ML-KEM-768 + X25519 hybrid) key-exchange group and an ML-DSA-65 certificate.
This is the agility ceiling anchor for the v5.0 D-04 consulting before/after demo — the "ideal
PQC-hybrid endpoint" that Plan 90-04 contrasts against the classical baseline.*

```bash
PROFILE_ARGS="--profile oqs-nginx" ./lab.sh up
```

**Image:** `openquantumsafe/nginx@sha256:6ca18ac692f347ea9d4c3fdab4231189f2146570cd03c4d8fb486bba208ef870`
(built 2026-05-18; pinned by digest — oqs-provider renames group names across releases, so `:latest`
is permanently forbidden for this service).

**Config:** `quantum-chaos-enterprise-lab/oqs-nginx/nginx.conf` — pins `ssl_ecdh_curve X25519MLKEM768`
and `ssl_protocols TLSv1.3` on the TLS server block. Mounted read-only into the container.

| Port | Service | Expected protocol | Expected condition / tag | Notes |
|-----:|---------|-------------------|--------------------------|-------|
| 39444 | oqs-nginx | TLS 1.3 direct | Negotiated group: `X25519MLKEM768` (NamedGroup 4588); Peer signature type: `ML-DSA-65` (`mldsa65`) | Host OpenSSL >= 3.5 required for handshake; see advisory note below |
| 39444 | oqs-nginx | TLS 1.3 cert | ML-DSA-65 certificate (post-quantum signature algorithm) | Quantum-safe cert chain — no classical RSA/ECDSA fallback |
| 39444 | oqs-nginx | TLS leaf record | `cert_pubkey_alg=ML-DSA-65`, `cert_pubkey_size` empty, `cert_sig_alg=ML-DSA-65`, `cert_issuer=CN=oqstest CA`, `cert_subject=CN=oqs-nginx`, `cert_not_after=2027-05-18 01:47:42`, `scan_error` empty; MEDIUM "TLS certificate issued by untrusted CA" | Recorded since Phase 255 (measured live 2026-12-06 on sslyze 6.3.1 and 7.0.1); earlier releases wrote a `TLS_ERROR: UnsupportedAlgorithm` scan error with no key or expiry |

**Loopback bind / live scan note:** Like all lab profiles, `oqs-nginx` binds `127.0.0.1:39444`.
Live scanner runs against this profile require `--allow-internal-targets`.

**Host OpenSSL compatibility note (advisory case):** The X25519MLKEM768 handshake requires the
scanning host to have OpenSSL >= 3.5 (or an oqs-provider build) with ML-KEM support compiled in.
On older hosts (OpenSSL < 3.5), `openssl s_client -groups X25519MLKEM768` will fail the
handshake — this is a host-side limitation, not a profile defect. Plan 90-02 (detection) handles
this via the advisory fallback path: when the direct probe fails due to group-name mismatch or
handshake failure, the scanner emits a `PQC_HYBRID_ADVISORY` finding documenting that the endpoint
appears to offer PQC-hybrid but the host client cannot complete the negotiation.

**Expected scanner findings (finalized Plan 90-04 — D-04 before/after agility demo oracle):**

#### Detection outcomes

- **On a host with OpenSSL >= 3.5 (genuine-component path, verified empirically 2026-05-22):**
  - Probe: `openssl s_client -connect 127.0.0.1:39444 -groups X25519MLKEM768 -tls1_3`
    emits `Negotiated TLS1.3 group: X25519MLKEM768` + `Peer signature type: mldsa65`.
  - Scanner endpoint: `protocol="TLS"`, `cipher_suite="X25519MLKEM768"`,
    `service_detail="pqc-hybrid-detected|group=X25519MLKEM768"`.
  - CBOM component: `quantum-safe` KEM — `x25519mlkem768` alias → existing classifier
    entry `mlkem768x25519-sha256` → `(CryptoPrimitive.KEM, NIST Level 3, 192-bit security)`.
  - Evidence counter: `pqc_hybrid_endpoint_count = 1`.

- **On a host with OpenSSL < 3.5 (advisory-fallback path):**
  - Probe: `openssl s_client -groups X25519MLKEM768` fails handshake (no shared groups).
  - Scanner endpoint: `protocol="ADVISORY"`, `scan_error_category="coverage_gap"`,
    `service_detail="pqc-hybrid-detected|advisory=openssl-too-old"`.
  - CBOM: advisory finding documenting that full detection requires OpenSSL >= 3.5 or
    OQS-compiled tooling (non-goal, deferred to v5.1).
  - Evidence counter: `pqc_hybrid_endpoint_count = 1` (D-05 — counter increments on both
    genuine and advisory paths so PQC-03 scoring works regardless of host OpenSSL version).

#### D-04 Agility before/after (consulting deliverable — Plan 90-03 scoring, Plan 90-04 oracle)

The headline claim: **a PQC-hybrid scan scores strictly higher on the agility subscore than an
equivalent classical-TLS-only scan.**  Verified live (2026-05-22, host OpenSSL 3.6.2):

| Scenario | `pqc_hybrid_endpoint_count` | Agility subscore (/25) | Overall score |
|----------|-----------------------------|------------------------|---------------|
| Classical TLS only (baseline) | 0 | 18 | 83 (GOOD) |
| PQC-hybrid endpoint present (oqs-nginx) | 1 | **25** (clamped) | 87 (EXCELLENT) |
| **Delta** | — | **+7 visible** (+8.0 bonus, clamped at /25) | +4 |

> **Live-run footnote (2026-05-22):** The human-verified live scan of the `tls-modern` classical
> baseline measured an agility subscore of **17** (RSA-only TLS posture on that specific scan
> context), whereas the canonical oracle documents **18** (derived from a 50% HIGH finding ratio
> with 4 endpoints in `tests/test_pqc_agility_bonus.py`). The PQC uplift claim holds either way:
> the live oqs-nginx scan returned agility **25**, strictly exceeding both 17 and 18.  The 18 row
> above remains the canonical documented reference for the before/after demo.

> **Current reading (2026-12-08, scoring 4.1, Phase 258):** an open MEDIUM finding now limits the
> readiness score to 95 (still EXCELLENT). The untrusted-CA MEDIUM below no longer leaves the score
> at 100: it limits it to 95.
>
> | Scenario | `pqc_hybrid_endpoint_count` | `cert_key_type_counts` | Agility subscore (/25) | Overall score |
> |----------|-----------------------------|------------------------|------------------------|---------------|
> | oqs-nginx alone, ML-DSA-65 leaf recorded, 1 open MEDIUM (untrusted CA) | 1 | `{'PQC': 1}` | 25 | 95 (EXCELLENT), "1 open MEDIUM finding — score limited to 95 (computed 100)" |
>
> This number is measured on the reproduction of the 2026-12-06 live scan's two rows (the ML-DSA-65
> leaf and the hybrid key-exchange row), scored by the Phase 258 code on both the report and the
> dashboard pipeline: `.planning/phases/258-one-calibration-profile/258-SCORE-MOVEMENT.md`, the
> oqs-nginx row and input M1 (the same untrusted-CA estate with an RSA-2048 leaf, also 100 -> 95).
> It is not a new live scan; the live lab re-scan is part of the Phase 258 human UAT. The reading
> below is kept as history.
>
> **Earlier reading (2026-12-06, scoring 4.0, Phase 255):** the table above predates scoring 4.0,
> and its Overall score column (83 / 87) no longer matches any current reading. A live scan of
> this profile alone, with the ML-DSA-65 leaf now recorded, measured:
>
> | Scenario | `pqc_hybrid_endpoint_count` | `cert_key_type_counts` | Agility subscore (/25) | Overall score |
> |----------|-----------------------------|------------------------|------------------------|---------------|
> | oqs-nginx alone, ML-DSA-65 leaf recorded (live 2026-12-06, sslyze 6.3.1) | 1 | `{'PQC': 1}` | 25 | 100 (EXCELLENT) |
> | oqs-nginx alone, before the leaf was recorded (same lab, pre-fix code) | 1 | `{'PQC': 0}` (TLS_ERROR row) | 25 | 97 |
>
> The agility column (25 with the hybrid row) still holds. The key exchange and the certificate key
> share one +8 credit, labelled "Post-quantum key exchange or certificate key" in the report
> drivers. The only finding is the MEDIUM untrusted-CA finding, which does not move the score.
> On the sslyze 7.0.1 line the same scan scored 98: that environment lacked two optional extras,
> and their INFO "Scanner skipped — optional extra not installed" rows count as scan errors.

Score engine details:
- Bonus weight: `agility_pqc_hybrid_bonus = 8.0` (SCORE_WEIGHTS key #37, Phase 90 PQC-03).
- Invariant: sum=283.0, count=37 (`tests/test_score_weights_invariant.py`).
- Bonus label in report drivers: `"PQC-hybrid key exchange (X25519MLKEM768)"`.
- Clamp: existing `_apply_weighted_impacts(score_cap=25.0)` — no second clamp.
- Orthogonal: five non-agility subscores are identical between the two scenarios.

Evidence dict used for the canonical agility contrast (from `tests/test_pqc_agility_bonus.py`):
```python
# 2 HIGH findings out of 4 endpoints → 50% HIGH ratio → −7 agility penalty → baseline 18/25
_base_evidence = {"finding_severity_counts": {"HIGH": 2}}
```

#### Discriminator (false-positive-free guarantee — Plan 90-04 regression test)

`tests/test_pqc_discriminator.py` asserts:

- **Positive arm (live, skipped when lab down):** `probe_pqc_hybrid("127.0.0.1", 39444)`
  returns `detected=True` + `negotiated_group="X25519MLKEM768"` against the running container.
- **Negative arm (always runs, subprocess mocked):** when `openssl s_client` output contains
  no "Negotiated TLS1.3 group: X25519MLKEM768" line (classical TLS alert / failed handshake),
  the probe returns `detected=False`.  A classical endpoint can never emit that line → zero
  false positives.
- Note: the negative arm uses mock subprocess output (not a Python `ssl.SSLContext` server)
  because host OpenSSL 3.6.2 supports X25519MLKEM768 natively and would make a local Python
  TLS server behaviorally identical to a PQC server.

**Requirements:** PQC-01 (lab profile), PQC-02 (detection), PQC-03 (scoring).
## Profile: fuzz-target

*Deliberately-weak FastAPI REST service for Phase 96 / LAB-01 active REST fuzzer validation, with a weak TLS front added in Phase 282 (D-09, D-10). All weaknesses are intentional (T-96-11 — isolated compose profile, off by default, never production).*

```bash
PROFILE_ARGS="--profile fuzz-target" ./lab.sh up --build
```

Two services: `fuzz-target` (the app, plain HTTP on 20100) and `fuzz-target-tls` (nginx, TLS on 20143, proxying to the app). Use `--build` once after upgrading: an image built before Phase 282 has no `/token` and accepts every token.

### Scan command (measured 2026-12-30, Phase 282)

The CLI fuzzes `https://<first target host>`. Put `localhost:20143` first in `fqdns` so the base URL carries the TLS port, and keep `localhost` second so the TLS and spec scanners see the plain host name:

```yaml
assessment: {name: fuzz, data_classification: internal, report_owner: Lab, timezone: UTC}
targets: {fqdns: ["localhost:20143", "localhost"]}
scan: {concurrency: 5, ports_tls: [20143]}
connectors: {enable_email: false, enable_broker: false}
security: {allow_internal_targets: true}
output: {directory: "./fuzz-out/rep", db_path: "./fuzz-out/q.db"}
```

```bash
export LABTOK=$(curl -s http://127.0.0.1:20100/token | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
REQUESTS_CA_BUNDLE="$PWD/quantum-chaos-enterprise-lab/certs/ca.crt" quirk --config config-fuzz.yaml \
  --openapi-spec http://localhost:20100/openapi.json --allow-internal-targets \
  --fuzz --fuzz-jwt-alg-confusion --auth-bearer LABTOK
```

`--auth-bearer` takes the variable name (`LABTOK`), not the token. The run needs a terminal and waits at `Type CONFIRM`; type `CONFIRM`. `REQUESTS_CA_BUNDLE` must be an absolute path to the lab CA, because the fuzzer's HTTP session verifies the front's certificate.

| Port | Service | Probe | Expected row (`service_detail`) | Severity | Notes |
|-----:|---------|-------|--------------------------------|----------|-------|
| 20143 | fuzz-target-tls | JWT alg-confusion | `alg_confusion` | CRITICAL | `rest_fuzz_observed:control=401;forged=200`. Finding title "JWT algorithm confusion: server accepted a forged HS256 token". Needs a valid RS256 token (see below) |
| 20143 | fuzz-target-tls | Weak cipher | `cipher_weak` | HIGH | `negotiated=NULL-SHA256` |
| 20143 | fuzz-target-tls | HSTS missing | `hsts_missing` | MEDIUM | HTTPS response without `Strict-Transport-Security`. Finding title "HSTS header missing on HTTPS API". Needs the token too |
| 20143 | fuzz-target-tls | TLS downgrade | `tls_downgrade_accepted` | LOW | `accepted=TLSv1.1` |
| 20143 | fuzz-target-tls | HTTP-only cred | `http_creds` | MEDIUM | An endpoint row only. It is not a finding here: the spec names the loopback server `http://localhost:20100`, so the finding is suppressed (scoring 4.3) |

The full run also lists these findings on `localhost:20143` from the generic TLS scanner (it reads the port because `ports_tls` names it): HIGH "Weak TLS cipher suites accepted", MEDIUM "TLS certificate issued by untrusted CA", MEDIUM "TLS certificate uses quantum-vulnerable RSA key", LOW "Legacy TLS cipher suites accepted", LOW "Legacy TLS versions allowed (TLS 1.0/1.1)". Count findings per scanner, not per port. Two side rows come from reading `localhost:20143` as a host name: a `CLOSED` / `UNREACHABLE` row, and a `BEARER_TOKEN` INFO row (`declared_algorithm (unverified)`). Ignore both.

**Without a valid token the oracle shrinks, and nothing reports an error.** With no `--auth-bearer` (run `no-token`, `05-fuzz-no-token.txt`), `alg_confusion` and `hsts_missing` do not appear: the fuzzer skips both probes silently. `cipher_weak`, `tls_downgrade_accepted` and `http_creds` still appear. A token from a different key behaves the same way, because `/probe` returns 401 for it.

**Without `REQUESTS_CA_BUNDLE`** (run `no-ca-bundle`, `05-fuzz-no-ca.txt`) the fuzzer's HTTP request fails certificate verification (`CERTIFICATE_VERIFY_FAILED`), logs `Fuzz request failed (failure 1/3)` and records a `probe_skipped` INFO row. `alg_confusion` and `hsts_missing` are lost again, and `cipher_weak`, `tls_downgrade_accepted` and `http_creds` remain.

The CA bundle also needs a leaf with an Authority Key Identifier: the front uses its own certificate (`certs/fuzz-target.crt`, made by `scripts/gen_lab_certs.sh`), because Python's strict X.509 check rejects a leaf without one, and the shared lab leaves do not ask for it (some OpenSSL builds add it anyway).

**Weak-target design:**
- `GET /openapi.json` — minimal OpenAPI 3.0 spec with an `http://` server URL, a `bearerAuth` security scheme and global `security` (spec-level `http_creds` trigger); `/probe` documents 200 and 401. `/token` is deliberately not listed: a listed unauthenticated operation adds a MEDIUM "API operations without authentication" finding. Since Phase 266 the global `security` means the OpenAPI scanner does not report `/probe` as unauthenticated.
- `GET /.well-known/jwks.json` — exposes the RS256 public key (JWKS fetch for the alg-confusion probe)
- `GET /token` — issues a valid RS256 token signed by the app's key (generated at start, lab only, not in the spec)
- `GET /probe` — returns 200 for an RS256 token signed by the app's key and for an HS256 token whose HMAC secret is the public key PEM (the deliberate alg-confusion flaw); returns 401 for no token, garbage, another key's RS256 token, a wrong-secret HS256 token, `alg: none` and a tampered payload. The 401 is the control the fuzzer needs before it counts the forged token as accepted
- No `Strict-Transport-Security` header on any response. On 20100 (plain HTTP) it is not reported; on 20143 (HTTPS) it is `hsts_missing`
- `fuzz-target-tls` offers `NULL-SHA256` and TLS 1.0 / 1.1 (`fuzz-target/tls/nginx.conf`), so the cipher and downgrade probes have something to find

**Correction (2026-12-30, Phase 282).** Before Phase 282 this section said that the TLS downgrade probe could not fire (the profile had no TLS listener), that the CLI could not reach the profile, and that `/probe` accepted every token. None of these holds now: the measured table above replaces them. Direct plain-HTTP fuzzing of port 20100 still gives only `http_creds`.

**lab.sh note:** `_derive_all_profiles()` discovers `fuzz-target` dynamically by parsing `docker-compose.yml` — **no `ALL_PROFILES` edit to `lab.sh` was needed** (LAB-01 rationale: dynamic discovery via `yq` or `grep` fallback, per `_derive_all_profiles` at line 58 of `lab.sh`).

**Phase 278-09 (2026-12-28), not run against this profile.** The lab's `fuzz-target` container was not started. A scratch check
with a spec declaring `http://api.example.com:8080` and the fuzzer pointed at an own loopback server (a scratch launcher
replaced the base URL) stored one OPENAPI `plaintext_server` HIGH row at api.example.com:8080 beside the `http_creds`
REST_FUZZ row, and both derivers listed the HIGH once and no `http_creds` finding. The CLI run then failed in
`write_reports` (offset-naive and offset-aware datetimes), so no CLI report was produced. The loopback INFO row (D-07) was not run.

**Scanner validation command (corrected 2026-12-30, Phase 282):** the CLI command in the "Scan command" block above, run for the first time against this profile in Phase 282. The earlier text here ("none through the CLI") held while the fixture had no TLS listener and `/probe` accepted every token. A direct call, `quirk.scanner.rest_fuzzer.run_fuzz_scan(base_url="http://localhost:20100", ...)`, still reaches the plain-HTTP port and gives only `http_creds` (MEDIUM): no `alg_confusion`, no `hsts_missing`, no TLS rows.

**Expected (CLI command above, with token and CA bundle):** five REST_FUZZ rows on `localhost:20143`: `alg_confusion` CRITICAL, `cipher_weak` HIGH, `hsts_missing` MEDIUM, `tls_downgrade_accepted` LOW and `http_creds` MEDIUM (endpoint row only). History: before Phase 282 the oracle expected no `alg_confusion` (the control token was accepted too), no `hsts_missing` (plain HTTP), and no `cipher_weak` / `tls_downgrade_accepted` (no TLS listener).

**Requirements:** LAB-01 (Phase 96 chaos lab fuzz-target profile).
