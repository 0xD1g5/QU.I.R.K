# labs/postgres-tls

**Phase 89 / LAB-01** — PostgreSQL with intentionally weak TLS configuration.

## Purpose

Provides a PostgreSQL target that exposes RSA key-exchange cipher suites (no forward
secrecy) on host port **39432**. QUIRK has no PostgreSQL STARTTLS probe, so it never sees the
suites; the DB connector (`connectors.enable_db`, `pg_targets: ["127.0.0.1:39432"]`, user and
password `chaos`) records SSL posture only.

The image's default `pg_hba.conf` applies (an earlier `pg_hba.conf` here was mounted but never
read, and Phase 282 removed it). That default accepts plaintext sessions. The connector connects
with `sslmode="disable"`, so its successful session shows the server allows plaintext.

## Intentional Weaknesses (D-02)

| Setting | Value | Why it is weak |
|---------|-------|----------------|
| `ssl_ciphers` | `AES128-SHA:AES256-SHA` | RSA key exchange — no perfect forward secrecy; quantum-vulnerable |
| `ssl_min_protocol_version` | `TLSv1.2` | TLS 1.2 only; TLS 1.3 disabled |
| `ssl_max_protocol_version` | `TLSv1.2` | Locks to TLS 1.2 |
| Cert | RSA-2048 self-signed | RSA-2048 is quantum-vulnerable |

**DO NOT use this configuration in production.**

## Expected Findings

With the DB connector configured (measured 2026-12-30): one endpoint row, `POSTGRESQL`,
`PostgreSQL/plaintext-connections-allowed (1 non-SSL)`, HIGH. The row is on the endpoint; it is not in the
findings JSON, and the dashboard view is unchecked. The weak suites, the TLS version and the RSA-2048
certificate are not observed by QUIRK.

## Cert Generation

```bash
cd labs/postgres-tls
make certs
```

Generates `certs/postgres-tls.crt` and `certs/postgres-tls.key`
(key `chmod 600`, the same mode `lab.sh` writes). The compose file mounts the host
key at `/staging/postgres-tls.key`, and the container installs its own
`postgres:postgres` 0600 copy at `/var/lib/postgresql/postgres-tls.key` before the
server starts, so it works on Docker Desktop and native Linux.

## Start

```bash
cd quantum-chaos-enterprise-lab
PROFILE_ARGS="--profile postgres-tls" ./lab.sh up
```

PostgreSQL will be available on `localhost:39432`.
