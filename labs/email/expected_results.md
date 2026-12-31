# Phase 32 — Email Scanner Expected Results

**Lab:** Postfix + Dovecot (Docker Compose profile `email`)
**Phase:** 32 — Email TLS Scanner
**Requirements covered:** EMAIL-01 through EMAIL-12
**Last updated:** 2026-12-30 (Phase 282 standard-port scan; 2026-12-28 Phase 278-09 live check of the complete suite check; Phase 265 STARTTLS/unreachable rules; first live capture 2026-04-27)
**Captured against:** sslyze 6.3.1 (primary path), Python 3.14, OpenSSL 3.x

## Lab Setup

Boot the dedicated email chaos profile. `lab.sh up`/`all`/`reset` generate
`labs/email/certs/{postfix,dovecot}.{key,crt}` automatically (D-12); `make
certs` remains available for manual regeneration and is shown below for a
direct `docker compose` invocation outside `lab.sh`:

```bash
make -C labs/email certs   # optional — lab.sh generates these automatically
docker compose --profile email --file quantum-chaos-enterprise-lab/docker-compose.yml up -d --build
```

Wait ~30s for both containers to report healthy:

```bash
docker compose --profile email --file quantum-chaos-enterprise-lab/docker-compose.yml ps
```

Expected status:

```
quirk-chaos-postfix-email   Up (healthy)   0.0.0.0:30025->25/tcp, 0.0.0.0:30465->465/tcp, 0.0.0.0:30587->587/tcp
quirk-chaos-dovecot-email   Up (healthy)   0.0.0.0:30110->110/tcp, 0.0.0.0:30143->143/tcp, 0.0.0.0:30993->993/tcp, 0.0.0.0:30995->995/tcp
```

## Scanning the lab on the standard ports (Phase 282, ORACLE-05)

The default host ports below are never probed by a scan. Publish the seven container ports on loopback at the
standard ports with the opt-in variables, after checking that nothing else listens on them
(`lsof -nP -iTCP -sTCP:LISTEN | grep -E ':(25|110|143|465|587|993|995) '`). Bind `127.0.0.1`: a bare port publishes a
weak mail server on every interface.

```bash
cd quantum-chaos-enterprise-lab
EMAIL_SMTP_HOST_PORT=127.0.0.1:25 EMAIL_SMTPS_HOST_PORT=127.0.0.1:465 \
EMAIL_SUBMISSION_HOST_PORT=127.0.0.1:587 EMAIL_IMAP_HOST_PORT=127.0.0.1:143 \
EMAIL_IMAPS_HOST_PORT=127.0.0.1:993 EMAIL_POP3_HOST_PORT=127.0.0.1:110 \
EMAIL_POP3S_HOST_PORT=127.0.0.1:995 PROFILE_ARGS="--profile email" ./lab.sh up
```

Scan with `connectors.enable_email: true` and one open port in `scan.ports_tls` (the scan needs at least one;
993 here), SNMP and brokers off:

```yaml
# config-email.yaml
assessment: {name: "email lab", data_classification: "internal", report_owner: "Lab", timezone: "UTC"}
targets:
  cidrs: [127.0.0.1]
scan: {concurrency: 20, ports_tls: [993]}
connectors:
  enable_email: true
  enable_broker: false
security: {allow_internal_targets: true}
output: {directory: "./email-out/rep", db_path: "./email-out/q.db"}
```

```bash
quirk --config config-email.yaml
```

Measured 2026-12-30 (default `tls_enum_mode`): eight rows (the seven mail ports plus the
993 TLS row) and these findings. The email findings are **7 HIGH** (weak cipher on 25, 465, 587, 143, 993, 110, 995) and
**1 MEDIUM** (STARTTLS downgrade on 25), matching the table under "Expected Findings". Because `ports_tls` lists 993,
the generic TLS scanner also sees 993 as a `TLS` row, which adds a HIGH self-signed certificate, a MEDIUM
quantum-vulnerable RSA key and a LOW legacy-suite finding on 993. The whole scan totals 8 HIGH, 2 MEDIUM, 1 LOW.
Handshakes by hand on 993: `openssl s_client -tls1_3` negotiates `TLS_AES_256_GCM_SHA384`, and
`openssl s_client -tls1_2 -cipher AES128-SHA` also completes, so the compose `OPENSSL_CONF` cap does not limit Dovecot to
TLS 1.2.

## Port Map

| Host port | Container port | Service                 | Notes                                                  |
| --------- | -------------- | ----------------------- | ------------------------------------------------------ |
| 30025     | 25             | Postfix SMTP (STARTTLS) | starttls-downgrade-risk MEDIUM expected (when port 25) |
| 30465     | 465            | Postfix SMTPS           | implicit TLS                                           |
| 30587     | 587            | Postfix submission      | STARTTLS, port-587 (no downgrade-risk finding)         |
| 30143     | 143            | Dovecot IMAP (STARTTLS) | TLS 1.3 default — see Dovecot caveat                   |
| 30993     | 993            | Dovecot IMAPS           | implicit TLS — TLS 1.3 default                         |
| 30110     | 110            | Dovecot POP3 (STLS)     | TLS 1.3 default                                        |
| 30995     | 995            | Dovecot POP3S           | implicit TLS — TLS 1.3 default                         |

## Expected Scan Output

Captured live against the booted lab on 2026-04-27. The scanner is invoked
via `scan_one_email(host, host_port, label, starttls_enum, timeout, ...)`
(see "Reproducing" below for the recommended invocation).

| Host port | Protocol      | TLS version | Cipher suite                   | Cert subject               | Cert pubkey | PFS   |
| --------- | ------------- | ----------- | ------------------------------ | -------------------------- | ----------- | ----- |
| 30025     | SMTP-STARTTLS | TLSv1.2     | TLS_RSA_WITH_ARIA_256_GCM_SHA384 | CN=postfix.chaos.local     | RSA-2048    | False |
| 30465     | SMTPS         | TLSv1.2     | TLS_RSA_WITH_ARIA_256_GCM_SHA384 | CN=postfix.chaos.local     | RSA-2048    | False |
| 30587     | SMTP-STARTTLS | TLSv1.2     | TLS_RSA_WITH_ARIA_256_GCM_SHA384 | CN=postfix.chaos.local     | RSA-2048    | False |
| 30143     | IMAP-STARTTLS | TLSv1.3     | TLS_CHACHA20_POLY1305_SHA256   | CN=dovecot.chaos.local     | RSA-2048    | False*|
| 30993     | IMAPS         | TLSv1.3     | TLS_CHACHA20_POLY1305_SHA256   | CN=dovecot.chaos.local     | RSA-2048    | False*|
| 30110     | POP3-STARTTLS | TLSv1.3     | TLS_CHACHA20_POLY1305_SHA256   | CN=dovecot.chaos.local     | RSA-2048    | False*|
| 30995     | POP3S         | TLSv1.3     | TLS_CHACHA20_POLY1305_SHA256   | CN=dovecot.chaos.local     | RSA-2048    | False*|

\* Dovecot rows: `tls_pfs_supported=False` is reported by sslyze because the lab's
cipher allowlist contains no ECDHE/DHE suites. Under TLS 1.3 the scanner does NOT
emit a non-PFS finding (D-12 — TLS 1.3 always provides forward secrecy at the
protocol level via key-share, regardless of the legacy PFS flag).

All certs verified `Verify return code: 18 (self-signed certificate)` via
`openssl s_client`. Both certificates are RSA-2048, self-signed, 3650-day validity.

## Expected Findings

Since Phase 278 every email TLS row carries the complete suite check (`tls_suite_check` = `clean`,
`weak` or empty, and the weak suite names in `tls_weak_suites`), and the HIGH "Weak cipher suite on
email TLS endpoint" is raised whenever a weak suite is accepted, also when the stored suite is better
(TLS 1.3). Measured 2026-12-28 on this lab's Postfix and Dovecot images through the whole pipeline
(`run_scan.main`, `tls_enum_mode: deep`, `connectors.enable_email: true`, standard ports 25, 465, 587,
143, 993, 110 and 995 on 127.0.0.1): the scan raises 8 email findings, with the STARTTLS-downgrade gate
keyed on `port == 25`:

| Severity | Title                                     | Host      | Port                   | Source         |
| -------- | ----------------------------------------- | --------- | ---------------------- | -------------- |
| MEDIUM   | STARTTLS downgrade risk on SMTP           | 127.0.0.1 | 25                     | EMAIL-08       |
| HIGH     | Weak cipher suite on email TLS endpoint   | 127.0.0.1 | 25, 465, 587           | EMAIL-09; stored suite `TLS_RSA_WITH_ARIA_256_GCM_SHA384`, TLS 1.2, 12 weak RSA key-exchange names |
| HIGH     | Weak cipher suite on email TLS endpoint   | 127.0.0.1 | 143, 993, 110, 995     | EMAIL-09; stored suite `TLS_CHACHA20_POLY1305_SHA256` (TLS 1.3), weak names `TLS_RSA_WITH_AES_128_CBC_SHA`, `TLS_RSA_WITH_AES_256_CBC_SHA`; text says a stronger suite is also offered |

**Severity counts:** HIGH = 7, MEDIUM = 1. Before Phase 278 the Dovecot ports raised no weak-cipher
finding because only the stored (TLS 1.3) suite was judged; the base tree (3c97495b) measured 3 HIGH
here. **D-11 layering verified:** port 25 emits BOTH the STARTTLS-downgrade MEDIUM AND the
weak-cipher HIGH because the (host, port, title) dedup keys differ.

Email rows get only the `evaluate_email_endpoints` findings above, on the report and on the
dashboard alike. Since Phase 228 the generic TLS certificate checks (self-signed, legacy TLS
version, undersized RSA key and so on) run only on `TLS` rows on both surfaces, so an email port
yields no self-signed finding even though its lab certificate is self-signed.

## STARTTLS Not Offered and Unreachable Ports (Phase 265)

This lab exercises **neither** case below: every Postfix and Dovecot STARTTLS port
(30025, 30587, 30143, 30110; see the Port Map) offers STARTTLS, and every port answers.
The expectations are stated here so a live run against a different mail server is
judged correctly, and the unit tests that substitute for a live lab are named.

**STARTTLS not offered (D-01..D-04).** The scanner checks the server's own capability
list before upgrading: `STARTTLS` in the SMTP EHLO reply, `STARTTLS` in the IMAP
CAPABILITY list, `STLS` in the POP3 CAPA list. If it is missing (or EHLO is rejected,
or CAPA returns `-ERR`), the endpoint is recorded as:

| Field                | Value                  |
| -------------------- | ---------------------- |
| `tls_blocker_reason` | `STARTTLS_NOT_OFFERED` |
| `tls_version`        | empty                  |
| `scan_error`         | none (no scan error)   |

It counts as assessed and raises one finding:

| Severity | Title                                 | Ports               |
| -------- | ------------------------------------- | ------------------- |
| HIGH     | Mail service does not offer STARTTLS  | 25, 587, 143 or 110 |

**Unreachable port (D-05..D-07).** No route to host, network or host down, or a DNS
failure is recorded as `tls_blocker_reason: UNREACHABLE` with no scan_error. It is
unanswered, like `CONNECTION_REFUSED` and `TIMEOUT`: never recorded as plaintext, no
finding, no CBOM component and no Data in Motion row.

**Email hosts (D-08/D-09).** The email scanner probes the TLS-candidate hosts plus every
other target host with an open scanned port. Target hosts with no open scanned port are
named in one INFO "Email scanner did not probe some target hosts" (coverage gap; no
score or confidence change).

**Substitute unit tests:**

- `tests/test_email_starttls_not_offered_265.py::test_smtp_ehlo_without_starttls_is_not_offered`
- `tests/test_email_starttls_not_offered_265.py::test_imap_capability_without_starttls_is_not_offered`
- `tests/test_email_starttls_not_offered_265.py::test_pop3_capa_without_stls_is_not_offered`
- `tests/test_email_starttls_not_offered_265.py::test_smtp_offering_starttls_still_negotiates_tls`
- `tests/test_email_starttls_not_offered_finding_265.py::test_scanner_produced_row_raises_one_high_on_both_surfaces`
- `tests/test_email_unreachable_265.py::test_unreachable_errno_records_unreachable`
- `tests/test_email_unreachable_265.py::test_dns_failure_records_unreachable`
- `tests/test_email_unreachable_265.py::test_cbom_emits_no_component_for_unreachable_row`
- `tests/test_email_host_derivation_265.py::test_three_host_fixture_probes_a_and_b_and_names_c`
- `tests/test_email_hosts_not_probed_finding_265.py::test_report_carries_the_notice_once`

## Live check of the suite check, closure and cost (Phase 278-09, 2026-12-28)

Run on this lab's own images in own containers on 127.0.0.1 standard ports, settings changed through
read-only scratch copies of `main.cf` and `10-ssl.conf`; the committed lab files are unchanged.

| State | Settings | Postfix 25, 465, 587 | Dovecot 143, 993, 110, 995 |
| ----- | -------- | -------------------- | -------------------------- |
| A | committed | TLS 1.2 only; RSA key exchange accepted; TLS 1.3 refused with a TLS alert; verdict `weak`, HIGH | TLS 1.3 offered (OPENSSL_CONF cap not effective) and TLS 1.2 RSA key exchange accepted; verdict `weak`, HIGH |
| B | Postfix: TLS 1.3 enabled, weak suites kept. Dovecot: weak suites kept plus ECDHE-RSA-NULL-SHA | stored suite becomes TLS 1.3; verdict `weak`; HIGH still raised, nothing closed | verdict `weak`; the HIGH text adds "no encryption" (NULL suite) beside "RSA key exchange" |
| C | TLS 1.2 with ECDHE-AES-GCM only, plus TLS 1.3 | refuses RSA key exchange and TLS 1.0/1.1 with TLS alerts; verdict `clean`; HIGH closed (`two_sided_verified`) | refuses by closing the connection; the scanner confirms with one handshake per version and one control; verdict `clean`; HIGH closed |

Connections seen by the server per port (Postfix `connect from` and Dovecot `-login:` log lines, one port
at a time through `scan_one_email`): states A and B, one weak step (TLS 1.2 and 1.3 enumeration): 170
(Dovecot 169); state C, both steps: 413 on Postfix (alerts are conclusive, no confirmation) and 420 on
Dovecot (413 plus the confirmation and control handshakes). Seconds per port 0.2 to 1.1; the whole email
phase of a scan took 1.1 s (A, B) and 2.5 s (C) against the 240 s port deadline; the base tree took 0.9 s.
Both servers stayed healthy and answered a greeting on all seven ports after about 3600 connections on Postfix.

**Closure with the STARTTLS ports also in `scan.ports_tls`.** When the operator lists a STARTTLS port (25, 587,
143, 110) in `scan.ports_tls` as well (nmap discovery does), the TLS scanner stores an `UNKNOWN` (`OPEN_NOT_TLS`) row
on that port. Measured in 278-09, closure refused the email finding on those four ports and the finding vanished
without a closure event (465, 993, 995 closed). Fixed in 278-09b (D-60): for an email finding, that exact row, current
or prior, is ignored when the email row at the port is a conclusive STARTTLS recheck (a completed handshake, and for
the suite titles the `clean` verdict); every other `UNKNOWN`, `CLOSED`, `scan_error` or NULL-protocol row still
refuses. All seven ports close with either port list.

**Rate limits.** With Postfix `smtpd_client_connection_rate_limit = 20` (and
`smtpd_client_event_limit_exceptions` emptied; the lab's `mynetworks = 0.0.0.0/0` otherwise exempts every
client) Postfix logged "Connection rate limit exceeded" 149 times each for ports 25 and 587 and 8 times for 465. In 278-09 the
rows of 25 and 587 had no TLS version, no verdict, no blocker and no error, and the score charged them as "STARTTLS missing"
with no finding. Since 278-09b (D-61) sslyze's inconclusive run returns to the built-in check, the greeting of which the limiting
Postfix refuses with a 421: the rows of 25 and 587 read `sslyze_fallback = not_conclusive` and `tls_blocker_reason =
NOT_ANSWERED` (an unanswered probe, like a timeout). They charge nothing (measured on the same two scans: STARTTLS missing 2 to
0), raise no finding, and close nothing (the weak finding stays `not_observed`, no closure event). On 465 the verdict stayed
`clean` (the limit acts after the handshake). Dovecot `process_limit = 1`,
`client_limit = 1` dropped connections ("client connections are being dropped") without changing the
verdict.

Not run: the high ports 30025 to 30995 through the pipeline (the scanner only knows the standard ports),
`mail_max_userip_connections` (applies after login), the REST profile.

## Caveats

### Dovecot 2.3.16 default TLS 1.3

Dovecot 2.3.16 (Ubuntu 22.04 stock) calls `SSL_CTX_set_min_proto_version()`
based on `ssl_min_protocol = TLSv1.2` but never calls
`set_max_proto_version()`. As a result Dovecot defaults to TLS 1.3 when the
client offers it. The lab's cipher excludes (no ECDHE/DHE) only apply to the
TLS 1.2 path; under TLS 1.3 OpenSSL's default cipher suites
(TLS_CHACHA20_POLY1305_SHA256 etc.) are negotiated regardless.

**Impact on findings (corrected 2026-12-28, Phase 278-09):** the stored suite of the Dovecot ports
(30143/30993/30110/30995) is the TLS 1.3 one, but the scanner now also enumerates TLS 1.2 and flags the
RSA key-exchange suites Dovecot still accepts, so those ports DO raise the weak-cipher HIGH, with the
suites named. Before Phase 278 they raised none. The Postfix ports (which hard-cap
`smtpd_tls_protocols = TLSv1.2`) raise it as before.

**To exercise the TLS 1.2 weak-cipher path on Dovecot:** pin client to TLS 1.2
explicitly (`openssl s_client -tls1_2 -cipher AES256-SHA …`). The lab serves
RSA-AES256-SHA / RSA-AES128-SHA in that case — exactly the weak path the
scanner detects when its enumeration walks TLS 1.2.

See `.planning/phases/32-email-scanner/32-05-SUMMARY.md` "Known Limitation —
Dovecot TLS 1.3 default" for the full rationale.

### OpenSSL 3.x TLS 1.0/1.1 limitation

The scanner host's OpenSSL 3.x library refuses to negotiate TLS 1.0 or TLS 1.1
even when the server offers them. This lab is configured
`ssl_min_protocol = TLSv1.2` to keep behavior deterministic — TLS-1.0/1.1
detection is NOT a Phase 32 expectation. (See
`.planning/phases/32-email-scanner/32-RESEARCH.md` "Pitfall 3".)

### Port 25 cloud egress

If the lab is run on a cloud VM where outbound TCP 25 is blocked, the scanner
reports `tls_blocker_reason: CONNECTION_REFUSED` for that endpoint and does
not emit findings — this is correct behavior per D-03.

### Layered findings on port 25 / 30025

A single port-25 endpoint emits BOTH a MEDIUM downgrade-risk finding AND a
HIGH weak-cipher finding (per D-11). The dashboard's `_dedupe_findings` does
NOT collapse these because they have distinct titles. This is intentional.

### sslyze required for full enumeration

The scanner has two paths:

1. **sslyze (primary):** enumerates ciphers regardless of client preferences.
   Detects RSA-only suites Postfix offers (TLS_RSA_WITH_ARIA_256_GCM_SHA384,
   AES128-SHA, AES256-SHA).

2. **stdlib fallback (secondary):** uses `ssl.create_default_context()`,
   which on modern Python (3.10+) excludes RSA-kex and other weak suites
   from the client's offer list. **Result: stdlib fallback CANNOT see
   Postfix's weak ciphers** — handshake fails with
   `SSLV3_ALERT_HANDSHAKE_FAILURE` and the endpoint records a `scan_error`
   instead of a cipher.

For consulting / regression validation, ensure sslyze is installed
(`pip install sslyze` or `pip install -e .[motion]`) before running the
expected-results comparison.

### Port mapping (lab vs. scanner)

The scanner's `EMAIL_PORTS` table is hardcoded to standard email ports
(25, 465, 587, 143, 993, 110, 995). The chaos lab maps host ports
30025…30995 → container 25…995 to avoid privileged-port binding on macOS.

For end-to-end run via `run_scan.py`, the scanner targets `localhost:25`
etc. — which on macOS without sudo is closed. Two reproducible paths:

- **(first choice since Phase 282) Opt-in host-port variables:** publish the standard ports on loopback with
  `EMAIL_*_HOST_PORT=127.0.0.1:<port>` (see "Scanning the lab on the standard ports" above) and run `quirk` normally.
- **Direct invocation** of `scan_one_email()` with host_port
  arguments — captures the scanner's behavior on the live lab without
  requiring privileged-port forwarding. Used to capture this document.
- **Privileged port forwarding** (`socat tcp-listen:25,fork tcp:localhost:30025`
  with sudo; the alternative to the variables) so `run_scan.py` exercises the full pipeline.

A future plan should consider parameterizing `EMAIL_PORTS` so the scanner can
target non-standard ports without privileged forwarding (tracked as a
Phase-32 followup item — not blocking for EMAIL-12).

## Reproducing

The sanctioned consulting/CI invocation is the full pipeline:

```bash
echo localhost > targets.txt
quirk init   # config.yaml ships connectors.enable_email: true (the standard profile also sets it)
quirk --targets-file targets.txt --config config.yaml
# Without --config a targets-file run starts the interactive setup wizard.
# Requires the lab on the standard ports: the EMAIL_*_HOST_PORT variables above (no sudo), or
# sudo socat to forward 25/465/587/143/993/110/995 → 30025/...
```

For lab-only validation (no privileged ports needed), invoke the scanner
module directly with host-port arguments:

```python
from quirk.scanner.email_scanner import (
    scan_one_email, ProtocolWithOpportunisticTlsEnum,
)
from quirk.engine.risk_engine import evaluate_email_endpoints

LAB_PORTS = [
    (30025, "SMTP-STARTTLS", ProtocolWithOpportunisticTlsEnum.SMTP),
    (30465, "SMTPS",         None),
    (30587, "SMTP-STARTTLS", ProtocolWithOpportunisticTlsEnum.SMTP),
    (30143, "IMAP-STARTTLS", ProtocolWithOpportunisticTlsEnum.IMAP),
    (30993, "IMAPS",         None),
    (30110, "POP3-STARTTLS", ProtocolWithOpportunisticTlsEnum.POP3),
    (30995, "POP3S",         None),
]
endpoints = [
    scan_one_email("localhost", port, label, starttls, timeout=8)
    for port, label, starttls in LAB_PORTS
]
# Optional: rewrite host ports → standard ports so EMAIL-08 (port==25 gate) fires
LAB_TO_STD = {30025: 25, 30465: 465, 30587: 587, 30143: 143, 30993: 993, 30110: 110, 30995: 995}
import copy
mapped = [copy.copy(e) for e in endpoints]
for e in mapped:
    e.port = LAB_TO_STD.get(e.port, e.port)
print(evaluate_email_endpoints(mapped))
```

The findings should match this document within the noise of timestamp /
scan_id fields. If a finding is MISSING that this document specifies, treat
as a regression in the scanner. If an UNEXPECTED finding appears, update
this document if the new finding is correct, or fix the scanner if not.

## Tear-Down

```bash
docker compose --profile email --file quantum-chaos-enterprise-lab/docker-compose.yml down
```
