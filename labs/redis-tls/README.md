# labs/redis-tls

**Phase 89 / LAB-02** — Standalone Redis with intentionally weak TLS configuration.

## Purpose

Provides an isolated Redis-TLS target that exposes RSA key-exchange cipher
suites (no forward secrecy). The pinned `redis:7.4.1-alpine` image offers only `AES128-SHA` and `AES256-SHA`
(it refuses to start with `DES-CBC3-SHA` alone), so `redis.conf` lists just those two; a live scan on 2026-12-28 enumerated only
`TLS_RSA_WITH_AES_256_CBC_SHA` and `TLS_RSA_WITH_AES_128_CBC_SHA` on port 39380. Earlier configs also listed `DES-CBC3-SHA`;
Phase 282 (ORACLE-04) removed it because the image never offered it. The scanner exercises `broker_scanner.py scan_redis_targets()`
on host port **39380** (TLS). Plaintext port **39379** is also exposed.

This is a **standalone** profile — it is NOT part of the `broker` profile. The broker
profile's `redis-broker` service is separate.

## Intentional Weaknesses (D-02)

| Setting | Value | Why it is weak |
|---------|-------|----------------|
| `tls-ciphers` | `AES128-SHA:AES256-SHA` | RSA key exchange; no PFS; quantum-vulnerable |
| `tls-protocols` | `TLSv1.2` | TLS 1.2 only; TLS 1.3 disabled |
| `tls-auth-clients` | `no` | No mutual TLS |
| Plaintext port | `6379` | Plaintext Redis exposed (no auth) |
| Cert | RSA-2048 self-signed | RSA-2048 is quantum-vulnerable |

**DO NOT use this configuration in production.**

## Expected Findings

| Finding | Severity | Rule |
|---------|----------|------|
| Weak cipher suite on broker TLS endpoint (RSA key exchange, no PFS), stored as `REDIS-TLS` with `service_detail` `REDIS-TLS:39380`, on TLS port 39380 | HIGH | REDIS-01 |
| Plaintext Redis listener (no auth), stored as `REDIS-PLAIN`, `REDIS-PLAIN:39379:PONG`, on port 39379 | HIGH | REDIS-02 |

Measured 2026-12-28 (Phase 277-07): with 39379 and 39380 in `connectors.broker_targets` the
39380 row reads `REDIS-TLS`, `TLSv1.2`, `TLS_RSA_WITH_AES_128_CBC_SHA`, empty `sslyze_fallback`.
The lab has no password, so only the `+PONG` form of the plaintext title can be shown. The
`redis-broker` service of the `broker` profile (ports 26379 and 26380) reads the same.

## Cert Generation

```bash
cd labs/redis-tls
make certs
```

Generates `certs/redis-tls.crt` and `certs/redis-tls.key`. The compose file mounts the host
key at `/staging/redis-tls.key`, and the container installs its own `redis:redis` 0600 copy at
`/etc/redis/certs/redis-tls.key` before the server starts, so it works on Docker Desktop and
native Linux.

## Start

```bash
cd quantum-chaos-enterprise-lab
PROFILE_ARGS="--profile redis-tls" ./lab.sh up
```

Redis will be available on:
- `localhost:39380` — TLS (weak ciphers)
- `localhost:39379` — plaintext
