# Phase 33 — Broker Scanner Expected Results

**Lab:** apache/kafka:3.7.0 + rabbitmq:3.12-management + redis:7-alpine (Docker Compose profile `broker`)
**Phase:** 33 — Broker TLS Scanner
**Requirements:** BROKER-LAB-01, BROKER-LAB-02
**Last updated:** 2026-12-08
**Image source:** Official images per CONTEXT.md D-15 (2026-04-27 revision) — Bitnami images cannot
configure cipher suites via env vars; only official images support the cipher-level control needed
for Success Criterion 4 (weak-cipher HIGH on ≥2 brokers).

## Lab Setup

Generate self-signed RSA-2048 certs, then start the broker profile:

```bash
cd labs/broker
make certs                      # generates certs/{kafka,rabbitmq,redis}.{crt,key}
cd ../../quantum-chaos-enterprise-lab
docker compose --profile broker up -d
```

Wait ~30s for all three healthchecks to pass:

```bash
docker compose --profile broker ps
```

Expected status:

```
kafka-broker      Up (healthy)   0.0.0.0:29092->29092/tcp, 0.0.0.0:29093->29093/tcp
rabbitmq-broker   Up (healthy)   0.0.0.0:25672->5672/tcp,  0.0.0.0:25671->5671/tcp
redis-broker      Up (healthy)   0.0.0.0:26379->6379/tcp,  0.0.0.0:26380->6380/tcp
```

Boot the QU.I.R.K. scan with broker scanning enabled. `quirk init` writes `config.yaml` with
`connectors.enable_broker: true` (the switch the standard profile also sets); add the lab's host
ports under `connectors.broker_targets` (see "Port binding on macOS" below). A targets-file run
with no `--config` starts the interactive setup wizard instead of scanning:

```bash
echo localhost > targets.txt
quirk init
quirk --targets-file targets.txt --config config.yaml
```

## Port Map

| External | Container | Service | Protocol | Notes |
|----------|-----------|---------|----------|-------|
| 29092 | 29092 | Kafka plaintext | KAFKA-PLAIN | Intentionally listening |
| 29093 | 29093 | Kafka TLS | KAFKA-TLS | Weak non-PFS RSA ciphers |
| 25672 | 5672 | RabbitMQ AMQP | AMQP-PLAIN | Intentionally listening |
| 25671 | 5671 | RabbitMQ AMQPS | AMQPS | Weak ciphers: DES-CBC3-SHA etc. (3DES is enumerated on this port) |
| 26379 | 6379 | Redis plaintext | REDIS-PLAIN | Intentionally listening |
| 26380 | 6380 | Redis TLS | REDIS-TLS | RSA key exchange, no PFS (AES128-SHA, AES256-SHA; 3DES is not offered by this image, measured 2026-12-28) |

## Expected Scan Output

| port  | protocol            | tls_version | cipher_suite                           | finding                    | severity |
|-------|---------------------|-------------|----------------------------------------|----------------------------|----------|
| 29092 | KAFKA-PLAIN         | -           | -                                      | kafka-plaintext-listener   | HIGH     |
| 29093 | KAFKA-TLS           | TLSv1.2     | TLS_RSA_WITH_AES_128_CBC_SHA           | weak-cipher                | HIGH     |
| 25672 | AMQP-PLAIN          | -           | -                                      | amqp-plaintext-listener    | HIGH     |
| 25671 | AMQPS               | TLSv1.2     | TLS_RSA_WITH_AES_256_CBC_SHA           | weak-cipher                | HIGH     |
| 26379 | REDIS-PLAIN         | -           | -                                      | redis-plaintext-no-auth    | HIGH     |
| 26380 | REDIS-TLS           | TLSv1.2     | TLS_RSA_WITH_AES_128_CBC_SHA           | weak-cipher                | HIGH     |

**Success criteria for the lab (per ROADMAP Phase 33 SC4):**
- Plaintext HIGH on all three brokers (ports 29092, 25672, 26379)
- Weak-cipher HIGH on at least 2 of 3 TLS broker ports (29093, 25671, 26380)

## Expected Findings

`evaluate_broker_endpoints(endpoints)` returns the following findings against the captured
endpoint list:

| Severity | Title                                              | Port  | Source |
|----------|----------------------------------------------------|-------|--------|
| HIGH     | Plaintext Kafka listener detected                  | 29092 | KAFKA-02 |
| HIGH     | Weak cipher suite on broker TLS endpoint           | 29093 | KAFKA-01 + weak-cipher |
| HIGH     | Plaintext AMQP listener detected                   | 25672 | RABBIT-02 |
| HIGH     | Weak cipher suite on broker TLS endpoint           | 25671 | RABBIT-01 + weak-cipher |
| HIGH     | Plaintext Redis listener (no auth)                 | 26379 | REDIS-02 |
| HIGH     | Weak cipher suite on broker TLS endpoint           | 26380 | REDIS-01 + weak-cipher |

**Severity counts:** HIGH = 6 (3 plaintext + 3 weak-cipher).
**Plaintext detection rules (Phase 257).** `KAFKA-PLAIN` needs the port to answer a Kafka
ApiVersions request with a reply that echoes its correlation id (a Kafka broker older than 0.10 is
not detected); `AMQP-PLAIN` needs a Connection.Start frame or an AMQP protocol-header reply to the
AMQP header. A bare TCP accept, a Redis `-ERR`, a RabbitMQ AMQP header reply (to the Kafka probe) or a
TLS alert is no longer a plaintext listener, so only 29092 gives the Kafka row and only 25672 the
AMQP row; the count stays 6 HIGH, one per port (re-measured 2026-12-08 after the Kafka config
mount fix described below). **Live measurement 2026-12-28 (Phase 277-07, HEAD dccaf2b1).** With `connectors.broker_targets` set to
the six ports (plus the `redis-tls` profile's 39379 and 39380 and the same eight ports in
`scan.ports_tls`), the stored rows are, one broker row per port: 29092 `KAFKA-PLAIN`
(`service_detail` `KAFKA-PLAIN:29092`), 29093 `KAFKA-TLS` (`KAFKA-TLS:29093`, `TLS_RSA_WITH_AES_128_CBC_SHA`),
25672 `AMQP-PLAIN` (`AMQP-PLAIN:25672`), 25671 `AMQPS` (`AMQPS:25671`, `TLS_RSA_WITH_AES_256_CBC_SHA`),
26379 `REDIS-PLAIN` (`REDIS-PLAIN:26379:PONG`), 26380 `REDIS-TLS` (`REDIS-TLS:26380`, `TLS_RSA_WITH_AES_128_CBC_SHA`).
The `sslyze_fallback` column is empty on all four TLS broker rows. Each TLS port also keeps the
TLS scanner's own `TLS` row, which reports the strongest suite it saw (`..._AES_256_CBC_SHA` on every
port), so the suite on the broker row and on the `TLS` row of one port can differ. The weak-cipher
HIGH on 25671, 26380 and 29093 is raised on the broker row, so each carries the label of the family
that answered (`AMQPS`, `REDIS-TLS`, `KAFKA-TLS`). Redis keeps its RSA key-exchange suites by IANA name
(`TLS_RSA_WITH_...`), not by the OpenSSL name (`AES128-SHA`). The lab has no password on either Redis,
so `-NOAUTH` and `-DENIED` cannot be shown live; the plaintext Redis title here is the `+PONG` one.
A configured port that answers as plaintext Redis (26379, 39379) also gets an INFO
`BROKER/target-unreached` advisory row, which this lab has always produced (see the defects in the
277-07 summary).

**Live measurement 2026-12-28 (Phase 278-09, HEAD 9e145dbd, `tls_enum_mode: deep`).** Every broker TLS row now
carries the complete suite check: 29093 (`KAFKA-TLS`) and 26380 (`REDIS-TLS`) store `tls_suite_check=weak` with
`TLS_RSA_WITH_AES_128_CBC_SHA, TLS_RSA_WITH_AES_256_CBC_SHA`; 25671 (`AMQPS`) stores `weak` with
`TLS_RSA_WITH_3DES_EDE_CBC_SHA, TLS_RSA_WITH_AES_128_CBC_SHA, TLS_RSA_WITH_AES_256_CBC_SHA`. The three HIGH
"Weak cipher suite on broker TLS endpoint" findings name those suites, and the report and the dashboard give the
same text (for example 25671: "Accepts weak TLS suites: broken cipher or hash, RSA key exchange (no forward
secrecy). Accepted: TLS_RSA_WITH_3DES_EDE_CBC_SHA, TLS_RSA_WITH_AES_128_CBC_SHA, TLS_RSA_WITH_AES_256_CBC_SHA. 3DES
is broken or too weak to protect traffic. RSA key exchange gives no forward secrecy (a stolen server key exposes
recorded sessions) and is quantum-vulnerable."). `sslyze_fallback` and `tls_blocker_reason` are empty on all
broker rows. The broker phase took 230.1 s on this tree and 230.1 s on the base tree (3c97495b), eight ports,
one host. Redis 26380 changed at run time through `CONFIG SET` (the lab file is unchanged):

| Redis state | `tls-protocols` / `tls-ciphers` | Row | Finding |
|-------------|---------------------------------|-----|---------|
| A, committed | `TLSv1.2` / `DES-CBC3-SHA:AES128-SHA:AES256-SHA` | TLSv1.2, `TLS_RSA_WITH_AES_128_CBC_SHA`, `weak` | HIGH raised |
| B | `TLSv1.2 TLSv1.3` / unchanged | TLSv1.3, `TLS_AES_256_GCM_SHA384`, still `weak` with both RSA suites | HIGH still raised, text adds "A stronger suite is also offered ...", nothing closed |
| C | `TLSv1.2 TLSv1.3` / `ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384` | TLSv1.3, `clean` | HIGH closed (`two_sided_verified`); 25671 and 29093 stayed open as controls |

openssl confirmed each state (B: TLS 1.3 and RSA key exchange both accepted; C: RSA key exchange refused with a TLS
alert). Redis, Kafka and RabbitMQ refuse a version or suite they do not offer with a TLS alert, so the refusal is
conclusive without a confirmation handshake. RabbitMQ 25671 also accepts TLS 1.1 (`AES256-SHA`) in this lab. All
three brokers stayed healthy through four scans. Not run: a real fix of Kafka or RabbitMQ (only Redis was changed).

**D-11 layering verified:** each broker host can emit BOTH a plaintext-listener HIGH (from
plaintext-port detection) AND a weak-cipher HIGH (from TLS-port enumeration), because the
(host, port, title) dedup keys are distinct.

## Verification

After running a scan, query the database to confirm findings:

```bash
sqlite3 quirk.db "SELECT host, port, protocol, cipher_suite FROM crypto_endpoints WHERE port IN (29092,29093,25672,25671,26379,26380)"
```

Verify the `broker_scan_json` nested payload on the first broker endpoint:

```bash
sqlite3 quirk.db "SELECT json_extract(broker_scan_json, '$.kafka') FROM crypto_endpoints WHERE broker_scan_json IS NOT NULL LIMIT 1"
```

The `broker_scan_json` column on the first broker endpoint contains a nested dict with keys
`kafka`, `rabbitmq`, `redis`, `azure_servicebus`, `aws_sqs` (per D-12).

Direct scanner invocation for lab validation (no full pipeline required):

```python
from quirk.scanner.broker_scanner import (
    scan_kafka_targets, scan_rabbitmq_targets, scan_redis_targets,
)
from quirk.engine.risk_engine import evaluate_broker_endpoints

all_eps = (
    scan_kafka_targets(hosts=["localhost"], timeout=8)
    + scan_rabbitmq_targets(hosts=["localhost"], azure_namespaces=[], sqs_regions=[], timeout=8)
    + scan_redis_targets(hosts=["localhost"], timeout=8)
)
findings = evaluate_broker_endpoints(all_eps)
for f in findings:
    print(f["severity"], f["port"], f["title"])
```

## Caveats

### Kafka server.properties mount path (corrected 2026-12-08, Phase 257 A-02)

`apache/kafka` (pinned `3.7.0`) reads a mounted config **only** from `/mnt/shared/config/` (its
`KafkaDockerWrapper` "mounted-configs-dir"). Until Phase 257 the Compose file mounted
`server.properties` at `/etc/kafka/server.properties`, which the image ignores, so the broker ran
on the image defaults (9092/9093 inside the container) and **nothing listened on 29092/29093**.
Docker Desktop's port proxy still accepted TCP connects on those host ports and then reset them,
so the old connect-only Kafka probe reported a `KAFKA-PLAIN` row on 29092 that no Kafka was behind.
The mount is now `/mnt/shared/config/server.properties`, and the healthcheck probes
`localhost:29092`, so a config that is ignored again shows as unhealthy. The TLS listener reads the
PEM key and certificate straight from the mounted `kafka.key`/`kafka.crt` through Kafka's
`DirectoryConfigProvider` (`ssl.keystore.key=${dir:/etc/kafka/secrets:kafka.key}`), so no combined
keystore file is needed. Verify with `docker logs chaoslab-kafka-broker-1 | grep "listeners ="`
(expect `PLAINTEXT://:29092,SSL://:29093,CONTROLLER://:9094`).

### RabbitMQ TLS 1.0 limitation

`ssl_options.versions.tlsv1` is intentionally omitted from `rabbitmq.conf`. Modern OpenSSL and
Erlang OTP 25+ (used by rabbitmq:3.12) reject TLS 1.0 as a hard error. TLS 1.1 + TLS 1.2 with
weak ciphers (DES-CBC3-SHA, AES128-SHA, AES256-SHA) is sufficient to trigger weak-cipher HIGH.

### Redis TLS cipher availability

`DES-CBC3-SHA` may not be negotiable if the scanner host's OpenSSL 3.x has disabled 3DES via the
security policy. In that case the scanner falls back to `AES128-SHA` or `AES256-SHA` — both still
fire weak-cipher HIGH. The `DES-CBC3-SHA` cipher is offered by the server and detected by sslyze's
cipher enumeration regardless of client-side policy.

### Port binding on macOS

The Kafka container listens internally on ports 29092/29093 (not 9092/9093). The scanner's default
Kafka port list targets 9092/9093. For end-to-end validation via `run_scan.py`, ensure the broker
target config uses the lab's host ports (29092/29093 etc.) or configure port forwarding.

## Tear-Down

```bash
docker compose --profile broker --file quantum-chaos-enterprise-lab/docker-compose.yml down
make -C labs/broker clean      # remove generated certs
```
