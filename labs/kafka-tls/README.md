# labs/kafka-tls

**Phase 89 / LAB-04** — Standalone Apache Kafka with intentionally weak TLS configuration.

## Purpose

Provides an isolated Kafka-TLS target using `apache/kafka:3.9.0` (KRaft mode) that
exposes RSA key-exchange cipher suites (no forward secrecy) and a plaintext listener.
The scanner exercises `broker_scanner.py scan_kafka_targets()` on host ports
**39092** (PLAINTEXT) and **39093** (TLS).

This is a **standalone** profile — it is NOT part of the `broker` profile. The broker
profile's `kafka-broker` service (apache/kafka:3.7.0) is unchanged.

## Intentional Weaknesses (D-02)

| Setting | Value | Why it is weak |
|---------|-------|----------------|
| `ssl.cipher.suites` | `TLS_RSA_WITH_AES_128_CBC_SHA,TLS_RSA_WITH_AES_256_CBC_SHA` | RSA key exchange, no forward secrecy; quantum-vulnerable |
| `ssl.enabled.protocols` | `TLSv1.2` | TLS 1.2 only; TLS 1.3 disabled |
| `listeners` | `PLAINTEXT://:9092,SSL://:9093,CONTROLLER://:9094` | Plaintext listener exposed alongside TLS |
| Cert | RSA-2048 self-signed | RSA-2048 is quantum-vulnerable |

**DO NOT use this configuration in production.**

## Expected Findings

| Finding | Severity | Rule |
|---------|----------|------|
| Plaintext Kafka listener detected, port 39092 | HIGH | KAFKA-02 |
| Weak cipher suite on broker TLS endpoint (RSA key exchange, no PFS), port 39093 | HIGH | KAFKA-01 |
| TLS certificate uses quantum-vulnerable RSA key, port 39093 (generic TLS row, needs `scan.ports_tls: [39093]`) | MEDIUM | TLS-02 |

With `scan.ports_tls: [39093]` the generic TLS row also adds a self-signed HIGH and a legacy-suites LOW (measured 2026-12-30).

## PEM Keystore Note

Uses `ssl.keystore.type=PEM` with the two-property form:
- `ssl.keystore.certificate.chain` — cert file path
- `ssl.keystore.key` — key file path

Both values come from `DirectoryConfigProvider` (`${dir:/etc/kafka/secrets:kafka-tls.key}`), as in the
`broker` profile's twin config. The file mounts at `/mnt/shared/config/server.properties`, the only path
`apache/kafka:3.9.0` reads a mounted config from; the old `/etc/kafka/` mount was ignored (Phase 282 ORACLE-01).

## Healthcheck

The healthcheck is `echo | openssl s_client -connect localhost:9093`, which needs no truststore or
client certificate. It exits 0 on the TLS listener and 1 on a plaintext one, so a config the image
ignores turns the service unhealthy.

## Cert Generation

```bash
cd labs/kafka-tls
make certs
```

Generates `certs/kafka-tls.crt` and `certs/kafka-tls.key` (key mode 0644, the same mode `lab.sh`
keeps, so the image's non-root user can read a host-owned key on native Linux).

## Start

```bash
cd quantum-chaos-enterprise-lab
PROFILE_ARGS="--profile kafka-tls" ./lab.sh up
```

Kafka will be available on:
- `localhost:39092` — PLAINTEXT
- `localhost:39093` — TLS (weak ciphers)
