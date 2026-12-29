# Phase 41 Timeout & Retry Audit (ROBUST-04)

This document is the canonical audit trail for QU.I.R.K.'s per-scanner timeout and retry policy as
of v4.5 (Phase 41 — CI Stability & Scanner Robustness). Every scanner reads its connection timeout
from a single source of truth: the `TimeoutsCfg` dataclass on `ScanCfg` in `quirk/config.py`. Hardcoded timeout literals and ad-hoc retry loops were removed
in Phase 41 Plan 03; this table reflects the post-refactor state.

Retry policy: `scan.retry` is retired (Phase 249). No scanner ever retried, so the table was removed
rather than wired. A config that still carries it loads, logs "`'scan.retry.<key>' has no effect and will
be removed`" per key, and nothing else happens. The per-scanner table below therefore has no retry
columns.

## Per-scanner audit table

| Scanner | Timeout slot | Default (s) | Bound | Canonical source |
|---------|--------------|-------------|-------|------------------|
| fingerprint | `fingerprint_seconds` | 4 | per call | `cfg.scan.timeouts.fingerprint_seconds` |
| tls | `tls_seconds` | 6 | per call | `cfg.scan.timeouts.tls_seconds` |
| ssh | `ssh_seconds` | 6 | per call | `cfg.scan.timeouts.ssh_seconds` |
| jwt | `jwt_seconds` | 10 | per call | `cfg.scan.timeouts.jwt_seconds` |
| container | `container_seconds` | 120 | per call | `cfg.scan.timeouts.container_seconds` |
| source | `source_seconds` | 300 | per call | `cfg.scan.timeouts.source_seconds` |
| dnssec | `dnssec_seconds` | 10 | per-target deadline, split into stages (DNSKEY queries by 60%, then NSEC, then the parent zone's DS check) | `cfg.scan.timeouts.dnssec_seconds` |
| saml | `saml_seconds` | 10 | per-target deadline across redirect hops (slow-drip peer and hostname resolution not bounded) | `cfg.scan.timeouts.saml_seconds` |
| kerberos | `kerberos_seconds` | 10 | one deadline of 4 x kerberos_seconds per target over every connect, request and reply; each leg gets kerberos_seconds or the time left; the LDAP leg has one hard deadline | `cfg.scan.timeouts.kerberos_seconds` |
| vault | `vault_seconds` | 10 | per call | `cfg.scan.timeouts.vault_seconds` |
| db_pg | `db_connect_seconds` | 5 | per call | `cfg.scan.timeouts.db_connect_seconds` |
| db_mysql | `db_connect_seconds` | 5 | per call | `cfg.scan.timeouts.db_connect_seconds` |
| broker_kafka | `broker_seconds` | 10 | per call | `cfg.scan.timeouts.broker_seconds` |
| broker_rabbitmq | `broker_seconds` | 10 | per call | `cfg.scan.timeouts.broker_seconds` |
| broker_redis | `broker_seconds` | 10 | per call | `cfg.scan.timeouts.broker_seconds` |
| email | `email_seconds` | 10 | per call | `cfg.scan.timeouts.email_seconds` |

## Notes

- **Default fallback:** Any code path that needs a generic socket timeout uses
  `cfg.scan.timeouts.default_seconds` (default 5s). All scanner-specific paths above use their
  dedicated slot.
- **Database scanners (`db_pg`, `db_mysql`):** Both share the `db_connect_seconds` slot; the
  underlying drivers (`psycopg2`, `pymysql`) accept the same connect-timeout semantics.
- **Broker scanners (`broker_kafka`, `broker_rabbitmq`, `broker_redis`):** All three share
  `broker_seconds`. Per-broker tuning was considered and deferred — the 10s default works for
  every probe pattern in the chaos lab.
- **Container / source scanners:** These run against in-process images / repos and therefore
  carry significantly higher timeouts (120s and 300s respectively). They are the dominant terms
  in the upper-bound formula when those connectors are enabled.
- **DNSSEC / SAML / Kerberos (Phase 249):** these three slots were previously not read (a fixed 10 s was
  used). They are read now. DNSSEC and SAML enforce one per-target deadline. Since Phase 276 the DNSSEC
  deadline is split into stages: name lookup and the DNSKEY queries end by 60% of it (the nameservers share
  that time, so a single slow nameserver gets at most 60% of the timeout, less its name lookup), the NSEC
  probe takes half of what is then left, and the DS check, which asks the parent zone's nameservers (at
  most three slices of the time left), takes the rest. A Kerberos target has one monotonic deadline of
  4 x kerberos_seconds (`KERBEROS_TARGET_TIMEOUT_MULTIPLIER = 4`) over every connect to every resolved
  address, request and reply; each leg gets min(kerberos_seconds, time left); the placeholder-realm probe
  of an IP target is one slice (TCP half, UDP the rest); a candidate realm that no longer fits is not
  probed. Since Phase 266 the LDAP leg is one hard deadline of
  kerberos_seconds (a worker thread joined against a monotonic clock), so a directory that answers a byte
  at a time is cut off; the IP-target worst case is tested offline
  (`tests/test_scanner_timeout_bounds.py`). Kerberos name resolution is not bounded on any leg. Residuals: a SAML
  peer that drip-feeds bytes is not bounded (the HTTP read timeout restarts per chunk) and SAML hostname
  resolution (`socket.getaddrinfo` in URL validation) is not bounded.
- **Unknown keys:** a key under `scan.timeouts` that is not a slot name is logged and ignored.

## Source-of-truth chain

Every scanner reads from the canonical `TimeoutsCfg`. Legacy hardcoded literals were
removed in Phase 41 Plan 03 (`feat({phase}-03)`-tagged commits in `quirk/scanner/`,
`quirk/discovery/`, and connector modules). The four legacy flat fields on `ScanCfg`
(`timeout_seconds`, `fingerprint_timeout_seconds`, `tls_timeout_seconds`, `ssh_timeout_seconds`)
remain as `@property` aliases that emit `DeprecationWarning` on read and route to the canonical
sub-table — see `quirk/config.py` and [`docs/configuration.md`](configuration.md) §"Timeout &
Retry Policy".

---

*Phase: 41-ci-stability-scanner-robustness*
*Plan: 06*
*Updated: 2026-04-29*
