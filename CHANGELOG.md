# Changelog

All notable changes to QU.I.R.K. (Quantum Infrastructure Readiness Kit) are documented here.
Format: based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); a few released sections also use
`Misc`, `Documentation` or `Known Limitations` headings. Version numbers use [SemVer](https://semver.org/)'s MAJOR.MINOR.PATCH form.

## [Unreleased]

## [5.35.1] - 2026-12-30

**Security: upgrade if you use the AD CS scanner with a username and password, then change that password.**

### Security

- AD CS scanner: an `ldaps://` target was opened as plain LDAP, so the configured password crossed the network in readable form. `ldaps://` now uses TLS from the first byte with no fallback, and the password is sent only to a server whose certificate verifies. **A plain `ldap://` target with a username and password is now refused before any connection** and reported as "AD CS checks not completed"; use `ldaps://`. Scans without a password work as before. **While such a target is refused its AD CS weaknesses are not assessed, so the score can go up; that is lost coverage, not an improvement.** Moving a target to `ldaps://` also changes its port, so its AD CS findings appear as new ones.

### Added

- `connectors.adcs_ca_file`: PEM file of a private CA, used to verify the directory's certificate. Also on the dashboard's Connectors panel.
- `security.allow_insecure_adcs_password` (default `false`): send the password over plain LDAP or to an unverified server. It is a server setting, in `config.yaml` or on the Server Settings page, so a person who can start a scan cannot switch it on.

### Fixed

- S/MIME and code-signing scanners: an `ldaps://` target now uses TLS. Both bind anonymously, so no password was exposed.
- S/MIME and code-signing scanners: a certificate the directory returns as `userCertificate;binary`, as OpenLDAP does, was skipped without a trace. It is now read, so the first scan after upgrading can show new HIGH findings on such directories.

## [5.35.0] - 2026-12-29

The AD CS, DNSSEC and Kerberos scanners now assess everything they reach and say plainly what they could not
check. The first scan after upgrading can show new scan errors, and lower confidence, on targets where checks were
silently lost before.

The broker scanner now probes broker-only hosts, names the type of a TLS broker from its own greeting, and
closes a weak-cipher finding only on proof. RSA-PSS certificate keys and API fuzzing under the spec's base path
are handled as what they are. **A scan now contacts the broker default ports (Kafka 9092 to 9094, RabbitMQ 5672 and
5671, Redis 6379 and 6380) on more hosts than before.**

**Scoring 4.3: scores change on upgrade, in both directions, and are not comparable with 4.2 or earlier.** The
curve and the ceilings are unchanged. What changed is which stored rows reach a ceiling or a counter. Measured on the
project's fixture families (171) and on a clean companion estate that scores 75: 4 families rose, 14 fell, 1 is no
longer computed, 18 moved without a change of the headline number and 134 did not move; against 172 estates (the clean estate alone, and the
clean estate with each family added) 6 rose, 12 fell, 12 moved without a change of the headline number and 142 did not move. Each change was traced to a single rule by reverting the rules one at a time. The largest fall
is 16 points for a family (84 to 68) and 14 for the estate (75 to 61): a broker or mail port that accepts a weak suite
beside a better one is now a HIGH finding, and a HIGH finding limits the score to 61. The largest rise is 2 points: an
estate that also holds an OpenAPI or REST fuzz scan error goes from 71 to 73 because the same row was charged twice
(the scan error itself still costs two points), and an estate with a directory that has no AD CS container goes from
73 to 75 because that is no longer counted as an error. The dashboard rescores every stored scan with the running
code, so after the upgrade a delta between two stored scans stays honest; a saved 4.2 report keeps its 4.2 number,
and only the Executive page shows the scoring version.

### Changed

- OpenAPI specs: a plaintext `http://` server in the spec is the HIGH finding "API spec declares a plaintext HTTP server" and operations with no security requirement are the MEDIUM finding "API operations without authentication", on the report, the dashboard and /print. They are read from the spec and say so. A server on `localhost`, `*.localhost`, 127.0.0.0/8 or `::1` is an INFO row. The two findings never close by themselves, because no stored evidence says which spec a scan read: close the ticket by hand after you fix the spec. Server URLs are stored as host plus port with no user information, Swagger 2 `host` and `schemes` are read, and all operations without a requirement are one row per API.
- Scoring: the two agility weights `agility_openapi_plaintext_ratio` and `agility_fuzz_crypto_posture_ratio` are removed, because the severity ceiling of the finding already charges the fact. A config that still sets either one loads without a warning and the value is ignored.
- Weak suites: a Kafka, RabbitMQ, Redis or mail port whose complete suite check found a weak suite raises "Weak cipher suite on broker TLS endpoint" or "Weak cipher suite on email TLS endpoint" (HIGH) also when the suite the server negotiates first is better, and the text says what is true of the suites (no encryption, no server authentication, export-grade or broken cipher, no forward secrecy). ECDHE and DHE with AES-CBC are not flagged. Mail ports get the same two-step check as brokers: the number of connections per port depends on the installed sslyze: on sslyze 6.3.1 about 170 when a weak suite is found at once and about 413 otherwise (up to 421 for a server that resets), on sslyze 7.1.0, which a fresh install gets, about 15 and about 33 (up to 69 for a server that resets), under a 240-second deadline per port, and a mail server may throttle or log them. The first rescan after the upgrade can show new HIGH findings.
- Score not computed: when the server cannot build or score the evidence, the dashboard and `/api/scan/latest` say "Not computed" with a fixed reason, never a score of 0 or POOR. Confidence is null in that case, not 0.
- Identity counters read what their finding reads: an S/MIME certificate counts once and is identified by its SHA-256 fingerprint (a second certificate that shared a serial number appears after a rescan), AD CS facts are read from delimited tokens instead of substrings, DNSSEC NSEC and DS mismatch cost identity points, and a directory that reports no AD CS container costs nothing.
- Broker scanner: every target host on which the port scan found any open port is now probed on the broker default
  ports, not only hosts with a TLS listener, a recorded plaintext Redis or a `broker_targets` entry. No new port is
  added. RabbitMQ credentials and the management probe still go only to those three kinds of host, also with
  `allow_cleartext_broker_probe` on, and a host probed only because some port was open gets a TLS row only when the
  broker answered its own greeting. A broker that demands a client certificate on such a host leaves no row: name it
  in `connectors.broker_targets`. Hosts left out are named in one INFO finding, "Broker scanner did not probe some
  target hosts" (also when no host has an open port, where the scan ends early, prints the notice and shows it as the
  broker scanner's coverage detail on the job page; and with nmap discovery for hosts that answered with nothing
  open). The notice says what is true on its path: the phase ran, the scan ended early, or the scan was resumed.
- Redis: a plaintext Redis that answers `-NOAUTH` or `-DENIED` is titled "Plaintext Redis listener" and described by what
  it answered; `+PONG` keeps "Plaintext Redis listener (no auth)". Severity, remediation and closure identity are the
  same, so a change of title is never shown as a change, in closure, tickets, Trends or Compare.
- RSA-PSS certificate keys are stored and shown as `RSA-PSS` with their size, and raise every finding an RSA key of
  that size raises. A CBOM made after a rescan names the key component `RSA-PSS-2048` where it said `RSA-2048`; a
  filter or diff on the old name sees a new one. Old scans keep `RSA` until rescanned.
- REST fuzzing sends its probes under the base path of the OpenAPI spec (for example `/v1`); the scheme, host and port
  still come only from the configured target. The consent prompt now shows a `Base URL:` line, and a
  `Base path note:` line when the spec's path was refused. An API under a prefix that used to answer 404 can now show an
  `hsts_missing` finding.
- Dashboard labels: an Identity card never reads "Clean". It reads Critical, At Risk, Needs Review, Low Risk or Info only by its worst finding, and with no finding above INFO it reads Incomplete when a check did not finish (a failed SAML or JWT target, a failed AD CS enumeration, a Kerberos check with no usable answer, a phase that tried and got no result), Failed, Skipped, Ran or Not Scanned. A note says "1 check was not completed" or "{n} checks were not completed" beside any label. The API has an additive `identity_checks` field. A phase refused for a policy reason (for example an internal target refused) that also left another target without a result reads Incomplete with the note "...; 1 other target gave no result", not Skipped; a phase refused as a whole stays Skipped.
- Findings page: the protocol filter lists All Protocols and 27 options in six groups, from one file the page and a test both read, so JWT/JWKS, Email, Containers, Code signing, Cloud and data protocols, Scan notices and an Other catch-all are filterable. Failed SAML and JWT targets and the JWKS verification finding are under Scan notices. Every finding has `quantum_risk_class` (Vulnerable, At Risk or none), set by the server beside the sentence, and the badge colours by it; the drawer shows the class and the sentence. The Source column names the scanner of the row, also for email, broker, code-signing, bearer-token and container findings, which used to read TLS or nothing. The findings JSON file is unchanged. The empty-result row adds "A protocol with no findings may not have been scanned." only when a protocol is selected.
- Executive page: the exposure sentence counts findings by `quantum_risk_class`. **The counts change and no score moved:** on the 171 fixture families harvest-now findings go from 61 to 67 and at-risk findings from 5 to 18, with 191 findings before and after. DSA, and the certificate-key findings for Ed25519, Ed448 and bare EC keys, are now harvest-now, weak hashes, broken ciphers and Kerberos weak encryption types are at risk, and NULL or anonymous suites and code-signing expiry are no longer counted as at risk. Executive counts, badges and Data in Motion severities can change after the upgrade with no change in the estate. Scores, subscores, finding keys, ticket fingerprints, closure keys and the findings JSON file are identical. A response with no class field on any finding (an older server) reads only "{n} findings across the inventory."
- Data in Motion tab: a broker or mail row with a weak-suite verdict is HIGH as in Findings (it read LOW "is using TLS" or OK), non-PFS mail is MEDIUM (it read LOW), and a broker or mail row with no TLS version reads INFO "TLS not confirmed". Tables have a Finding column, broker rows a severity badge and each broker family a "Worst" pill instead of OK and AT RISK. The tab still lists rows Findings does not have: clean TLS endpoints, and a broker on TLS 1.0 or 1.1 as HIGH. Cipher suite names wrap only after an underscore. The Compliance Map assessment chips, including "Stale — recalculate", stay on one line, and /print leaves space under the unanswered-areas sentence.
- QRAMM: a practice area with no answered question reads Not assessed on the Compliance Map and `/print` although other areas of its dimension have answers, and is left out of the framework counts. An unanswered area still counts as 0 in its dimension's score, and a sentence on the Scorecard, the Compliance Map and `/print` says which areas. No QRAMM score, overall or maturity changed. No report file shows QRAMM.
- Firmware CVE catalog: the six entries were checked again against their sources on 2026-12-29. Nothing changed.

### Fixed

- Mail and broker suite check: the check now also runs on sslyze 7, through one adapter chosen by feature detection, and it no longer reads a plain-text answer (such as a shared connection limit's 421) or a transient alert as a refusal: a refusal counts only when it is a TLS alert or protocol error of a closed list, and anything else needs two confirmations each followed by an accepted control handshake, else the verdict stays empty. The deadline of a mail port starts when its sslyze worker is granted, the wait for one is bounded and its warning no longer blames a stalling host, and a broker's sslyze run is bounded too; a listening broker port that got no run is listed as a not-assessed error row (`sslyze_fallback` `no_sslyze_slot` or `sslyze_timeout`) that scores nothing. The Data in Motion tab shows a weak mail verdict with no version as a weak suite.
- A `--fuzz` scan's REST fuzz findings, including a CRITICAL algorithm confusion, are in the command-line report, its score, the CBOM input and its exports. Before, the dashboard showed them and the CLI did not, so a scan could read 84 GOOD on the command line and 34 POOR on the dashboard. A real `--fuzz` run no longer fails with a datetime error while writing its report, and a resumed scan keeps its fuzz rows.
- A mail server that limits connections (an SMTP 4xx greeting, an IMAP BYE, a POP3 -ERR, a close before the greeting, or an sslyze run that ended no TLS command) is no longer charged as missing STARTTLS or as plaintext, raises no finding and closes none. Its row says `NOT_ANSWERED` or `sslyze_fallback = not_conclusive`. A port no worker was free for says `no_sslyze_slot` or `NOT_ASSESSED`.
- A mail finding closes on its own port's row, only when a complete check of that port read `clean`. The TLS scanner's "unknown, not TLS" row on a STARTTLS port no longer keeps it open. A reset, a close or a timeout is no longer read as a refused suite.
- Closing "Weak cipher suite on email TLS endpoint" is no longer possible after TLS 1.3 is switched on while weak TLS 1.2 suites remain.
- Reports no longer print `user:pw@` stored in older OpenAPI rows (the Technical report, the HTML endpoint inventory, the scan list target and Compare).
- Broker TLS rows on a port you list in `broker_targets` are named after the broker that answers (Redis PING, Kafka
  ApiVersions, AMQP header), so a TLS Redis reads REDIS-TLS and RabbitMQ AMQPS instead of KAFKA-TLS. A port nobody
  answers keeps a best-guess label, and the finding says the type could not be confirmed. A Redis TLS row on a
  listed port is now recorded at all.
- "Weak cipher suite on broker TLS endpoint" closes only after a complete rescan of that port (TLS 1.0 to 1.3, every
  command finished, at least one suite accepted, none weak) or when the port now answers in plaintext only. Before, any
  broker row with a TLS version closed it, also when TLS 1.3 had been added beside the same weak suites. The first
  rescan after upgrading is needed before an old finding can close. Each enumerated TLS broker port costs about 400
  extra connections on sslyze 6.3.1 and far fewer on sslyze 7.1.0, and brokers may log many failed handshakes while it
  runs. A weak suite that is not the stored
  suite now raises the finding too (scoring 4.3).
- Two broker rows with no TLS version never stand beside a successful row of the same host and port.

- AD CS: a CA certificate returned as `cACertificate;binary`, or under any other attribute option, is now read, so a
  CA with a weak signature hash or a small RSA key is reported instead of being skipped.
- AD CS: the scanner asks only for attributes the directory's schema publishes, so a directory without an attribute
  that no check reads (such as `msPKI-Minimal-Key-Size`) no longer loses every template check.
- AD CS: a check that gave no result, such as an unreadable CA certificate, a missing schema attribute, a search that
  ended in an LDAP error, or a certificate container the directory reports as missing, is now one INFO finding,
  "AD CS checks not completed", that says what was lost. Before, such a row read as "Informational protocol
  observation", or nothing was recorded. No finding for the lost part is not a clean result.
- DNSSEC: DS records are now read from the parent zone's nameservers. Before, the scanner looked for them at the
  zone itself, where a real zone does not publish them, so a broken or SHA-1 DS record at the parent was usually not
  found. The scanner now sends one DS query to the parent zone's nameservers for each signed zone.
- DNSSEC: every nameserver of a zone is asked, and the chain is judged for each one, so a zone is no longer called
  unsigned or valid because the first nameserver that answered said so. When only some nameservers fail, the "DNSSEC:
  DS MISMATCH" finding names them.
- DNSSEC: a DS or NSEC check that gets no answer is now one INFO finding, "DNSSEC checks not completed", counted as a
  scan error, instead of being read as "no record". It also stops a scan from marking earlier findings for the
  same zone as resolved.
- DNSSEC: a zone that a validating resolver refuses because its chain of trust is broken is now assessed through the
  zone's own nameservers, instead of reading as unreachable.
- Kerberos: a domain controller in a child domain (for example `dc.ad.corp.com` serving `AD.CORP.COM`) is now
  found and reported under its real realm. When the first guess, the last two labels of the name, is wrong, the
  scanner asks the same host for the realm its reply, its directory or its parent domain names. This adds failed
  ticket requests to the domain controller's log.
- Kerberos: a KDC addressed by IP address that sends nothing is now reported as a KDC that did not answer, not as
  an unknown realm, and a KDC that listens only on UDP is now assessed. One deadline of four times
  `scan.timeouts.kerberos_seconds` now covers every connect, request and reply for a target.
- DNSSEC: a nameserver that does not answer is no longer invisible. When one nameserver of a zone gave no usable
  authoritative answer (silent, SERVFAIL, non-authoritative, unusable keys, or never asked), or the address of a
  nameserver name could not be looked up, the zone gets the INFO finding "DNSSEC checks not completed", which names
  them, on signed and unsigned zones. Before, a scan where one nameserver stopped answering could mark an earlier
  RSASHA1 or DS MISMATCH finding as resolved, and the first scan after upgrading can show this new row on zones
  with a dead nameserver.
- DNSSEC: when the DS records match some of a zone's nameservers and not others, the "DNSSEC: DS MISMATCH" finding no
  longer says the DS matches no DNSKEY. It says some nameservers break the chain, names them, and advises bringing
  them in line with the zone's current signed copy and leaving the DS records unchanged unless a key rollover is in
  progress or the zone is signed by more than one DNS provider.
- DNSSEC: a dead system resolver no longer makes every zone unreachable at the default `dnssec_seconds`, and no longer
  hides a zone whose chain is broken from the validating resolver beside it: the configured resolvers are asked one at
  a time, each with its own share of the lookup's time.
- DNSSEC: a DNSKEY record that cannot be read beside readable ones is now reported in "DNSSEC checks not completed"
  instead of being dropped silently. The recommendation of that finding follows the cause: the nameservers, the
  scanner's DNS resolver, the DNSKEY records, or `scan.timeouts.dnssec_seconds`.
- Kerberos: a scan that could not reach a realm the host itself named, and found no encryption types, no longer marks
  an earlier weak-encryption finding (RC4, DES) as resolved. A Kerberos row with no encryption types never counts as
  proof that a weak type is gone, and when a realm the host named was not reached the row is a scan error that names
  it. This applies to old stored rows too. A weak type is marked resolved only when the realm it was found in was read
  again; clean encryption types of another realm on the same host leave it open, also when the old realm was retired. When another realm on the same host did give encryption types, one extra
  row names the realm that was not reached.
- AD CS: a search that fails after returning entries now says its checks "may be incomplete" instead of "were not
  run", whether it stopped with an LDAP result or with an error. A search that returned no entry says its checks were
  not run, and a check lost to a missing schema attribute is named even when the search then failed.
- Kerberos and DNSSEC: a realm ending in a newline is refused, the realms-tried list says "no_preauth" for a parent-domain
  guess that answered without pre-authentication, and a stored AD CS row with a damaged `cause` no longer raises.
- Contrast: dashboard label badges keep their colour on hover, the `/print` HIGH label and Safe chip use dark text (2.8:1 and 2.3:1 before, 7.5:1 and 9.2:1 now), and the HTML and PDF report's CRITICAL, HIGH, LOW and INFO badges use four new colour values (4.98, 6.98, 6.88 and 5.50:1). Report text, structure and data are unchanged.
- Data in Motion tab: the email table fits a 1280 px window again; the new Finding column had pushed the Warning column behind a sideways scroll bar.

## [5.34.1] - 2026-12-27

This patch corrects two dashboard pages that could state something untrue, and one recommendation. No score
changes. The dashboard shows the corrections for scans you already have; run `quirk` again to refresh a report, ticket or
SIEM export written by an earlier release.

### Fixed

- The Storyline drawer said a finding was not linked to a remediation theme when the scan had stored that link. This
  affected many finding types, such as JWT algorithm confusion, weak Kerberos encryption, weak SAML certificates and
  plaintext Kafka, and a weak-cipher finding on an endpoint that was also REST-fuzzed. These findings now show their theme. The drawer says a finding is not mapped to a theme only when its
  type has none, and otherwise says the theme could not be determined.
- Compare's Endpoints tab could list TLS version, cipher and certificate changes that had not happened, for example when
  only one of the two scans used `--fuzz`, when a host had several open ports, or when a handshake failed in one scan. It
  now compares each host, port and protocol, reports a change only when both scans observed a value, and names the port.
  Changes on a second port, and a mail server that stopped offering STARTTLS, are now listed. S/MIME, AD CS and code-signing certificates are
  no longer compared there; their changes are on the Findings tab.
- The HIGH "Weak TLS cipher suites accepted" finding advised replacing MD5 in signing. It now advises removing the weak
  suites, in reports, the dashboard, tickets and SIEM export. The finding's title, severity and ticket identity are
  unchanged.

### Changed

- API consumers: `changed_endpoints[].reason` on `GET /api/compare` now starts with the port, for example
  `port 443: tls_version changed`, and can read `TLS in one scan, plaintext in the other`.

### Documentation

- The 5.34.0 release notes said that every report and the dashboard state that 4.2 scores are not comparable with
  earlier ones, and that no REST fuzz row stored by an earlier release raises a finding. Both statements are corrected.
- The configuration guide no longer says automatic closure of REST fuzz findings is scheduled. It is not supported yet.

## [5.34.0] - 2026-12-27

Operator Surfaces Truth. What the dashboard, exports, notifications, tickets and guides tell you now matches what the
scan did. The score version moves to **4.2**: a new scan with REST fuzzing can score much lower than under 4.1, and
scores from the two versions are not comparable. Scans that do not use `--fuzz` are not affected by the change.

### Added

- API consumers: `ScanMeta.scan_run_id` on `GET /api/scan/latest`, `CompareScanSummary.status` and
  `CompareFinding.instance` on `GET /api/compare`, and `ExportPdfRequest.expected_scan_id` on the Export PDF request.
  All four are additive.
- New error code `QRK-DASHBOARD-016`: the latest scan changed after the page loaded, so the PDF would not match the
  screen. Reload the page and export again.
- Each notification channel (Slack, email, webhook) accepts an `allow_internal` option in `config.yaml`, so a
  relay or webhook on a private address can be used. It is `config.yaml`-only: Server Settings refuses it and shows it
  read-only, and cloud-metadata and link-local addresses are refused when the destination is checked before sending.
- Every finding on the dashboard now carries a `finding_key`, an identifier that is unique within one derived list and
  stable when the same scan is derived again. It is not shown on screen. New endpoint
  `GET /api/findings/by-key/{finding_key}/storyline` returns a finding's Storyline by that key.
- `docs/cli-reference.md`: a generated reference listing every `quirk` command, subcommand and flag with its value
  form and default, built from the live argument parsers so it matches the installed version.

### Changed

- The Identity cards and the Export PDF's Scan Coverage section now word the `disabled-by-config`, `missing-extra`,
  `missing-binary` and `no-eligible-targets` skips in plain language instead of showing the raw reason.
- Export PDF failures now appear as alerts that say what failed, instead of one generic message.
- API consumers: validation errors (HTTP 422) from the dashboard API no longer include the submitted value. Each
  `detail` entry now carries only `type`, `loc` and `msg`; `input`, `ctx` and `url` are removed.
  The port-list errors (`advanced.ports_tls`, `advanced.tls_designated_ports` and `custom_ports`) on `POST /api/jobs`
  and `GET /api/config/effective`, and the `targets` error on `POST /api/jobs`, now return a fixed sentence that names
  the field, not the rejected token. The CLI still names the bad token.
- The effective-config panel's "Raw YAML" tab is now "Raw JSON". The content is unchanged.
- `quirk ticket create` now exits 0 when every ticket was dispatched, 3 when some failed and 2 when all failed, instead
  of 0 whatever happened. Its summary line gives the counts.
- The ticket fingerprint now includes a finding's `instance`. On the first `quirk ticket create` after upgrading, each
  JWKS, SAML, S/MIME or AD CS finding that carries an instance opens one new ticket, and the old ticket stops receiving
  updates. Close the old ticket by hand.
- Drift notifications compare the two most recent complete scan runs and no longer pair with a sensor push, so a
  scheduled run may alert, or stay quiet, differently than before. The score is unchanged and Trends is unchanged.
- REST fuzz results are findings on every surface (the report, dashboard, `/print`, Compare, Trends, notifications,
  merge, and the `findings-*.json` that `ticket create` and SIEM export read). Five kinds: CRITICAL "JWT algorithm
  confusion: server accepted a forged HS256 token", HIGH "Weak TLS cipher suites accepted", LOW "Legacy TLS versions
  allowed (TLS 1.0/1.1)", MEDIUM "HSTS header missing on HTTPS API" and MEDIUM "Spec sends authenticated requests to a
  plaintext HTTP server (declared in the spec, not tested)". Before, those rows were inventory only. Rows stored by
  earlier releases for `cipher_weak`, `tls_downgrade_accepted`, `hsts_missing` and `alg_confusion` carry no
  observation marker and raise no finding, but a stored CRITICAL or HIGH row still counts in the REST fuzz agility
  term, which reads the stored severity.
- Readiness score: scoring v4.2 — not comparable with v4.1 or earlier scores. `tls_downgrade_accepted` rows are now LOW
  and `hsts_missing` rows MEDIUM, so neither counts toward the REST fuzz agility term. Measured on a companion estate
  that scored 75 under 4.1: one JWT algorithm confusion finding moves it from 74 to 30 (GOOD to POOR), and one weak-cipher
  finding from 74 to 61 (GOOD to MODERATE). 34 and 69 are the CRITICAL and HIGH severity ceilings that the computed
  score is compressed onto, not the score. A missing-HSTS or legacy-TLS finding moves it from 74 to 75, and stored rows
  from the three fixed probes, and stored `alg_confusion` rows from before the control-token check, stay at 74. The curve, weights and ceilings are unchanged.
- The scope signature's sensor set now records the sensors whose data is in the scan, not the enrolled fleet, so it is
  empty for a CLI scan. The signature version is unchanged, so no install loses closure across the upgrade.
- API consumers: `FindingStoryline.finding_id` may now be null, and the response gains `finding_key`.
- The operators guide's command list (section 21) and the configuration guide's CLI Flag Reference now link to the
  generated `docs/cli-reference.md` instead of listing flags and defaults. Section 21 no longer has a Key flags column,
  and the Scan and Serve flag tables are replaced by links plus a list of the conditions that apply to particular
  flags.
- The guides no longer say `quirk wizard` accepts the scan flags. It takes no options besides `-h`/`--help` and
  `--version`; any other argument is a usage error.
- The `--help` text of 12 flags now says what the flag really does. `--allow-internal-targets`: only the SAML scanner
  emits the HIGH advisory, link-local addresses stay refused, and broker probes ignore the flag.
  `--allow-cleartext-broker-probe`: one HIGH advisory per RabbitMQ host, none for Redis. `--allow-insecure-jwks`: one
  HIGH finding per JWKS URL, not counted in the readiness score. `--fuzz`: reads the spec from
  `scan.openapi_spec_path`, which `--openapi-spec` overrides, and is skipped with no spec.
  `--fuzz-jwt-alg-confusion`: runs only when `--auth-bearer` supplies an RS256 token, and reports only if a
  bad-signature control token is refused. `--fuzz-budget`: 1 to 500, checked only when `--fuzz` is set.
  `--enable-bacnet`: sends Who-Is plus two ReadProperty requests. `--score-profile`: overrides
  `intelligence.profile`. `--resume`: the cache is read only with `--cache`. `--db-path`: progress is written only
  with `--job-id`, and it moves the `--resume-scan-id` checkpoints. `--auth-basic`: a value with no colon is rejected.
  `quirk serve --insecure`: names `security.api_token` as well as `QUIRK_API_TOKEN`, and exit code 2.
- The configuration guide's REST-fuzzing flag rows were corrected the same way: `--fuzz` reads
  `scan.openapi_spec_path` (which `--openapi-spec` overrides), the JWT algorithm confusion probe needs an RS256
  `--auth-bearer` token, and the `--fuzz-budget` limits apply only when `--fuzz` is set.

### Fixed

- The QRAMM Scorecard's Dimension Radar no longer cuts off "(not assessed)" beside a dimension name, its bottom label no
  longer touches the chart, and the chart scales down on narrow screens.
- A QRAMM dimension that scores below 1.0 now reads "Below Basic" in the Dimension Summary and the Maturity Distribution,
  matching the Overall Maturity card. It read "Basic" before. No score changes.
- On the Health Check page, a re-run clicked just as the first results appear, and which then fails, now moves keyboard and
  screen-reader focus to the error message. The focus could stay on the button.
- `--resume-scan-id` now reads stage checkpoints from `--db-path` when it is given, the file the scan wrote them
  to and the one `--list-resumable` lists from. It used to read only the config's `output.db_path`, so a scan run with a
  different `--db-path` was listed as resumable but re-ran every stage. Endpoints are still read from `output.db_path`.
- Export PDF follows the scan on screen. With no scan selected it sends that scan's run key, and for a scan
  without one it refuses with `QRK-DASHBOARD-016` if a newer scan has finished, instead of printing the wrong scan.
- Export PDF for a scan that no longer exists answers at once with `QRK-DASHBOARD-005`, and a `/print` page
  that cannot load its scan reports its own error. The Playwright install hint no longer appears for failures that
  have nothing to do with Playwright.
- Compare marks an Incomplete or Running scan as provisional and withholds that side's score, subscores
  and counts, instead of presenting partial numbers as final.
- Compare shows a finding's instance, so two findings on one URL that differ only by instance appear as two
  rows, and a malformed comparison response shows the error card instead of a blank page.
- The Export PDF Scan Coverage headline counts only the phases that should have run, with phases turned
  off in config shown as "not enabled" and hidden when they are the only phases that did not run.
- The Exposure Map tab says "Exposure map could not be computed" and shows the server's reason when the map
  failed or there is no completed scan, instead of the "No path data available" card.
- The executive verdict says why it has no rating. "Readiness score not computed — no domain had assessable
  evidence." for a scan that assessed nothing, and "Verdict not available: no recognised rating was stored with this
  scan." when the rating is missing or unrecognised. The old "pre-v5.21 data" wording is gone.
- The effective-config raw tab is labelled "Raw JSON", and the TLS-Designated Ports field says what it does
  and that nothing is scanned differently.
- Enabling Vault with no token now warns, in the panel and in the server's `credential_warnings`, that the
  Vault phase will be skipped and recorded as missing credentials. The panel sees only the form, so it adds "unless a
  Vault token is already configured on the server"; the server warns only when no token is set anywhere. The other
  connectors say the scan will still try without credentials.
- Starting a scan and previewing its effective config now reject the same connector overlay values. `10.0`,
  `"10"` and `true` for an integer key are refused by both.
- The sidebar scan-date badge names the scan on screen ("Viewing scan" or "Latest scan"), refreshes when a
  scan finishes and on each page change, and says "Scan list could not be loaded" instead of "No scan yet" when the
  list fails.
- The Executive Scanner Status category is shown in plain words and wraps inside its cell instead of
  running into the detail text.
- A question catalog that fails to load shows an error strip with Reload Questions, the Scorecard no longer
  reports every dimension as not assessed, a failed reload no longer announces "Compliance map updated.", and the
  compliance map's coverage status is a closed set of values.
- The QRAMM Scorecard shows the session's saved score when the page opens, without a new Calculate Score.
- The finding storyline says "Not mapped to a remediation theme" only when the finding's type maps to no
  theme, and otherwise says the theme cannot be determined.
- All sidebar links are reachable on a 877px-tall window, and a fade at the bottom of the link list shows
  when more links are below.
- The roadmap Projected score has enough contrast in the light theme.
- A notifications config that exists but cannot be parsed now logs one WARNING naming the file and the
  error class, instead of turning notifications off with no sign.
- A Slack delivery skipped for a missing `slack_sdk` or an unset webhook env var is recorded as `skipped`
  with its reason, not as `ok`.
- The drift notifier no longer treats a sensor push as the previous session.
- `quirk ticket create` prints one `ERROR: ticketing backend init failed` line for an unreachable backend
  instead of a traceback, and keeps its failed audit rows on a fresh database.
- The ticket re-key documentation names the findings that really re-key.
- `quirk export --siem` exits 0 once every event was delivered, an empty findings list included, and reports a
  failure to write the audit log as a warning instead of exit 2.
- The reason an OT/ICS probe was stripped from a scheduled run now reaches the scheduler's stderr.
- `quirk export --siem` now sends every event when the audit database path cannot be used (for example a parent
  directory that is a file), and exits by the delivery count with the audit-log WARNING. It used to send nothing and
  exit 2.
- A webhook URL pasted into `slack_webhook_env` by mistake is no longer stored in the audit log or written to the
  log. The skip reason is `configured webhook env var name is invalid or not set`, and every skip reason is screened
  for credentials before it is stored.
- The Slack channel no longer follows HTTP redirects. A redirect is recorded as a failed delivery, as on the webhook
  channel.
- With `allow_internal: true` (notification channels) or `--allow-internal-targets` (URL-fetching scanners),
  link-local addresses (`169.254.0.0/16`, `fe80::/10`) and the AWS ECS and EKS credential, `fd00:ec2::/32` and OCI
  `192.0.0.192` metadata addresses are now refused too. Before, only `169.254.169.254`, `fd00:ec2::254` and
  `100.100.100.200` were refused when the option was on.
- `quirk ticket create` counts a findings entry that is not a JSON object as one failed dispatch and goes on, instead
  of stopping with exit 2. When audit rows cannot be saved after tickets were dispatched, the error gives the ok and
  failed counts and no longer says that no audit records were saved.
- `quirk ticket create` no longer creates the audit database when the chosen backend's block is missing from the
  config.
- `hsts_missing` no longer fires when the server sends the header in a different letter case, or over plain HTTP.
- `cipher_weak` no longer fires on every TLS 1.3 server, and now detects NULL suites. A run without a `cipher_weak` row
  does not prove the server refuses weak suites: the probe can only offer suites the scanning host's OpenSSL builds.
- `tls_downgrade_accepted` now detects TLS 1.0 and 1.1 under OpenSSL 3's default security level.
- `alg_confusion` records one row per run instead of one per operation.
- `alg_confusion` is no longer reported for an endpoint that ignores the `Authorization` header. After the forged
  token gets a 2xx, the fuzzer sends the same token with a bad signature and records the finding only if that one is
  refused with 401 or 403. `alg_confusion` rows stored by earlier releases raise no finding. The fuzz-target lab's
  `/probe` accepts every token, so it no longer produces this finding.
- `hsts_missing` is judged only on successful (2xx or 3xx) HTTPS responses, and is reported only when none of them
  carried the header. Servers that send the header only on successful responses (nginx `add_header` without
  `always`) are no longer reported because a fuzzed request drew a 404.
- A REST fuzz row's observation marker must now carry the value its probe records, the legacy-TLS probe reports only
  TLS 1.0 or 1.1, the weak-cipher probe no longer offers single-DES suites (the weak-cipher check never counted them),
  and one response with malformed headers no longer ends a fuzz run.
- The finding title the docs promised for `http_creds` ("Spec sends authenticated requests to a plaintext HTTP server
  (declared in the spec, not tested)") now renders.
- Finding keys are unique and stable within a scan, including findings that share a title at one host and port.
- The Storyline opens for every finding. Identity, container and service findings, which have no endpoint id,
  used to show a disabled Storyline button.
- Email, broker, code-signing and bearer-token findings on `/api/scan/latest` now carry their endpoint row's
  id, segment, sensor and compliance mappings, so the segment filter includes them.
- Enrolling or revoking a fleet sensor between two identical CLI scans no longer blocks closure
  verification with a scope mismatch.

### Security

- The six entries of the hardware firmware CVE catalog were checked again against their sources on 2026-12-27: NVD for
  all six, and the vendor record and advisory for the Juniper entry. Nothing changed.

### Known defects

- A REST API that answers a bad token with 400 or 422, instead of 401 or 403, produces no JWT algorithm confusion
  finding, because the control check needs a refusal to compare with.
- A later scan does not close REST fuzz findings automatically.
- The print view and Export PDF label a QRAMM practice area "Self-assessed" when any other area of its dimension was
  answered, even if none of its own questions were.
- An unreachable Jira server takes about 100 seconds to fail.
- An IPv6 literal as the email channel's SMTP host is not supported.
- Merged, notification and Trends findings still use the console's current designated TLS ports, not the list a scan ran
  with.

## [5.33.0] - 2026-12-23

Evidence Truth. Hardware, CBOM compliance properties, sensor history, mail and broker detection, and API and
identity detection now record only what the scan observed. Scores keep scoring version 4.1 and stay comparable with
5.32.0: a stored scan scores exactly as before, and a new scan can score differently because it records more, as
measured under Changed and Fixed. The 5.32.0 advice to use one database per engagement is withdrawn: a scan's report
lists only its own hardware.

### Added

- Server Settings: new 'Require current sensor pushes' option (off by default).
- Sensors page: new Push check column.
- API consumers: `GET /api/scans` sessions gain `score_error` (`ScanSession.score_error`, default `false`), and
  `GET /api/trends/timeline` gains `unscored_sessions` (`TrendTimelineResponse.unscored_sessions`, default `0`). Both are
  additive.
- API consumers: `GET /api/findings/{id}/storyline` accepts an optional `scan_id` query parameter (additive). The
  dashboard sends the selected scan.
- Database: a nullable `sensor_pushes.scanned_at` column, added in place by the server at start-up or by
  `quirk db migrate`. Existing rows are not backfilled; they keep ordering by receipt time.
- Database: nullable `hardware_devices.scan_run_id` (indexed) and `hardware_devices.push_payload_id` columns, added in
  place by the server at start-up or by `quirk db migrate`. Existing rows are not backfilled.

### Changed

- Sensor sessions on History, Compare, Trends and the headline are scored with the calibration of the first merge at or
  after the session's last scan, not the newest merge. A session pushed after the newest merge reads balanced with the
  "Calibration not recorded for this scan; scored as balanced." note until a merge covers it, and then moves once.
  Past sensor scores can change when their covering merge recorded a different calibration from the newest one. The
  scoring formula and the scoring version (4.1) are unchanged; the merged view still uses the newest merge.
- History and Trends keep working when one session fails to score: History shows that row as "Score unavailable" with
  `—` counts, and Trends leaves its point out and says how many sessions it could not plot. Before, the whole request
  failed.
- The finding storyline drawer's score lift now equals the remediation roadmap's lift for the selected scan, including
  rows pushed by sensors and older rows with no scan run id, which used to show no lift.
- Sensor pushes and air-gap `.qpush` imports are ordered by scan time, not by receipt time, so an older file imported
  late no longer replaces a sensor's newer push. Receipt time breaks ties. A sensor's last-seen time is unchanged.
- `quirk sensor enroll` no longer generates or prints an unused "Enrollment token". It prints one stderr line that
  points at the token from `quirk console enroll`. The Sensors page empty state names both enrol steps, console first.
- CBOM consumers: the `quirk:fips140-3-status` property on algorithm components is no longer derived from the NIST
  quantum security level. It is read from a sourced table (`quirk/compliance/fips_approved.py`: SP 800-140C/D, SP
  800-131A Rev. 2, FIPS 186-5, SP 800-186, FIPS 203/204/205, SP 800-227 and the FIPS 140-3 Implementation Guidance)
  and has three values, `approved`, `non-approved` and the new `unknown`. Values flip in both directions: RSA (2048
  bits and up), ECDSA, EdDSA, SHA-2 and HMAC are now `approved`, where the old level rule called them
  `non-approved`; ChaCha20-Poly1305, `sntrup761` and the Kyber round-3 draft hybrids are now `non-approved`, where
  the old rule called them `approved`. The OpenSSH ML-KEM hybrids `mlkem768x25519-sha256`,
  `mlkem768nistp256-sha256` and `mlkem1024nistp384-sha384` read `non-approved` (the Implementation Guidance names
  only the TLS 1.3 hybrids; under review). A name not in the table reads `unknown`. This is an algorithm-level
  statement, not a CMVP module validation, and the report's algorithm inventory reads a whole cipher-suite string as
  `unknown`. The report's algorithm inventory now names a TLS certificate key with its size (`RSA-2048`, `RSA-1024`),
  as the CBOM does, so a 1024-bit RSA key reads `non-approved` in the report as well as in the CBOM. Only an RSA, ECDSA,
  EC, Ed25519, Ed448 or DSA key takes the size suffix; other key names (`RS256`, `RSASHA256`, `ssh-rsa`, `ML-DSA-65`)
  keep their bare name and are judged at the smallest size seen. For keys found outside TLS (JWT, DNSSEC, SSH) the
  report and the CBOM can name the same key differently, but both reach the same FIPS status. When one
  bare-name algorithm component (for example `RSA` from code-signing or JWT keys) stands for keys of several sizes, it
  carries the worst status seen and the key size that produced it, whatever the endpoint order; between sizes with the
  same status it names the smaller key.
- CBOM consumers: three judgement calls in the FIPS 140-3 table. X25519 on its own reads `non-approved`
  (it is not an SP 800-56A Rev. 3 scheme), while the TLS 1.3 hybrid `X25519MLKEM768` reads `approved`, because the
  Implementation Guidance accepts that hybrid's combiner. Diffie-Hellman group exchange in SSH reads `approved` on
  the assumption that the negotiated group is a safe-prime group of 2048 bits or more: QUIRK does not record which
  group was used.
- CBOM consumers: HTTP, UNKNOWN and ERROR scan rows no longer produce a `protocol:tls` component (or a certificate or
  algorithm component), so a CBOM no longer lists a TLS protocol for an endpoint that spoke plaintext HTTP or
  returned no handshake. Plaintext HTTP leaves one `quirk:coverage-note` property on the root component, `plaintext
  endpoint — HTTP service uses no TLS; no cryptographic material observed`, and remains a HIGH finding.
- CBOM and report consumers: `quirk:cmvp-coverage` now names Active CMVP certificates only. Certificates CSRC lists
  as Historical appear in a new `quirk:cmvp-historical` property, and the report's CMVP column labels them
  "Historical (not a current validation)" or reads "No Active module in the CMVP catalog." when only Historical
  certificates exist. Nothing counts a Historical certificate as current coverage.
- `quirk/compliance/cmvp_cache.json` is now schema 1.1 (`schema_version` `1.1`): each module carries `status` and `sunset_date`,
  re-read against CSRC for all 53 certificates (18 Active, 35 Historical). A new freshness test fails when an Active
  certificate's `sunset_date` has passed.
- `quirk compliance cmvp status` prints Active and Historical columns, and its JSON output gains
  `active_module_count` and `historical_module_count`. An Active certificate past its sunset date is not counted as
  Active, is listed in the new `lapsed_active_certificates` / `lapsed_active_count` keys, and makes the command report
  STALE (exit 1).
- The CycloneDX specification version of the CBOM stays 1.6.
- A mail server that answers on an SMTP, IMAP or POP3 STARTTLS port (25, 587, 143 or 110) without offering STARTTLS
  is now recorded as assessed and raises a new HIGH finding, "Mail service does not offer STARTTLS", on the report and
  the dashboard. Before, the same server was stored with a scan error and raised no finding of its own. Measured on a
  two-endpoint estate: the changed endpoint plus one ordinary TLS 1.3 server, the score moves from 71 to 61 (one HIGH
  limits it to the top of MODERATE), and scan confidence rises from 68 to 100 because the row is no longer a scan
  error. A server that offers STARTTLS and then fails the handshake still records a scan error, and so does an SMTP
  server that answers EHLO with a temporary reply such as "421 too many connections" or rejects both EHLO and HELO.
  The CBOM no longer lists a TLS protocol component for a mail port that does not offer STARTTLS.
- A mail port that cannot be reached (no route to the host, network or host down, or a DNS lookup failure) is now
  recorded as unreachable, like a refused port. It no longer counts as plaintext mail or as missing STARTTLS, and it
  is no longer a scan error (measured on a two-endpoint estate: the changed endpoint plus one ordinary TLS 1.3 server,
  71 -> 75).
- The email scanner now probes every target host on which any scanned port answered, not only hosts with a TLS port,
  so a mail-only host is assessed. Target hosts it did not probe (none of their scanned ports answered) are named, up
  to ten, in a new INFO notice, "Email scanner did not probe some target hosts", on the report and the dashboard. The
  notice changes neither the score nor the confidence (measured on a two-endpoint estate: the changed endpoint plus
  one ordinary TLS 1.3 server, 75 -> 75); probing a mail-only host adds that host's own mail findings.
- A resumed scan keeps every email and broker finding of the interrupted scan: all six email protocols, plaintext
  Kafka, AMQP and Redis, the broker advisories and the new email notice. Before, a resumed report kept only one of the
  six email protocols and silently dropped the rest.
- Plaintext Redis on any scanned port is now found by the port fingerprint stage, which sends one PING, and is
  reported as HIGH "Plaintext Redis listener (no auth)" instead of MEDIUM "TLS handshake blocked assessment" or
  "Unknown open service" (measured on a two-endpoint estate: the changed endpoint plus one ordinary TLS 1.3 server,
  73 -> 61; confidence rises to 100). Only a real Redis reply to PING (`+PONG`, `-NOAUTH` or `-DENIED`) counts as
  plaintext Redis, so another service on a port configured for Redis, such as a POP3 server greeting with `+OK`, no
  longer raises that HIGH (measured on the same two-endpoint estate, 61 -> 75). A Redis listener found by the
  fingerprint stage is recorded once, not a second time by the broker scanner, and its host stays in the broker
  scanner's host list, so the broker scanner still probes that host's default broker ports (Redis TLS on 6380,
  Kafka, AMQP) as it did when the Redis port was treated as a TLS candidate.
- The Data in Motion tab no longer lists a refused, timed-out or unreachable port 25 as a STARTTLS stripping risk; only
  a port 25 on which TLS was negotiated is. It shows the new HIGH "Mail service does not offer STARTTLS", and an
  email row on which TLS was not negotiated reads INFO "TLS not confirmed" instead of being shown as using TLS.
- The readiness score version stays 4.1: no scoring rule changed, and a stored scan scores exactly as before (its
  rows are not re-classified until the target is scanned again). The score movements above come from what new scans
  record and which findings they raise.
- REST fuzzing: `http_creds` is now one MEDIUM, spec-level row, "Spec sends authenticated requests to a plaintext
  HTTP server (declared in the spec, not tested)". It fires when the spec's top-level `servers` list has an `http://`
  URL and the spec declares authentication, whether or not a credential was given; Swagger 2.0 `schemes`/`host` are
  not counted. It used to be HIGH and fire only when a dispatched URL was `http://` and a credential existed. As a
  MEDIUM row it no longer counts toward the fuzz posture score input.
- Chaos lab: the `fuzz-target` fixture's spec declares a bearer security scheme, so it still produces `http_creds`.
  Rebuild the image (`docker compose build fuzz-target`). Its global `security` also means the OpenAPI scanner no
  longer reports `/probe` there as an unauthenticated endpoint.
- Pinned HTTPS connections (the REST fuzzer, its JWKS fetch and the alg-confusion probe) now check the server
  certificate against the original host name and send it as SNI and `Host`, while still connecting only to the
  address QUIRK validated. A certificate valid only for the IP address no longer passes.
- Score inputs from these changes (the scoring version stays 4.1; no weight, curve or formula changed): `http_creds`
  leaves the fuzz posture count (no movement on the CLI path, which produced no such row before); authenticated fuzz
  probes can now surface `hsts_missing` and `alg_confusion` where a 401 used to hide them; merge, notifications,
  Trends and the dashboard per-scan views apply the console's designated TLS ports, which moves a plaintext HTTP row
  on such a port to "HTTP on TLS-designated port" (no movement when the console sets no ports); IP-address Kerberos
  targets can now show etype rows, so weak etypes can appear; and a Kerberos realm-unknown row counts as a scan error.

### Fixed

- A scan's report (HTML, PDF and DOCX), its CBOM, and the dashboard's per-scan hardware findings, print view and
  Export PDF list only the hardware devices that scan found. Before, they listed every device recorded in the
  database, including devices found by other scans and other engagements, the known defect in 5.32.0, so one database
  per engagement is no longer needed. A device whose probe failed in a scan is left out of that scan's report rather
  than taken from an earlier scan. The readiness score does not read hardware rows, so no score moves.
- The Hardware page and its drift, re-probe and lifecycle views stay fleet-wide and now say so on screen, with a "Last
  seen in scan" column. Hardware recorded before this release has no scan on record: those devices read "Scan not
  recorded (before 5.33)" in the fleet views and are left out of every per-scan surface.
- The merged sensor CBOM carries the same firmware CVE ids and confidence (`quirk:hw-cve-ids`) as a per-scan CBOM for
  the same device, and lists only the hardware in the sensor pushes and scans that the merge covers. Before, it had
  no firmware CVE ids and listed every device in the database.
- REST fuzzing sends the operator's `--auth-*` credential on its ordinary probes, only over HTTPS to the configured
  base host, never on the forged alg-confusion probe and never over plaintext HTTP. Redirects are not followed, and
  the secret is redacted from every log record of the run, including the HTTP library's debug lines. Before, the
  fuzzer sent no credential, so a protected API answered 401 and looked clean.
- `--fuzz` with a spec given as an in-scope URL now fuzzes that spec: the fuzz phase reuses the copy the OpenAPI
  phase fetched, with no second fetch. Before, a URL spec was silently not fuzzed. When no spec was loaded the fuzz
  phase records "OpenAPI spec was not loaded; nothing to fuzz".
- `--fuzz-budget` below 1 is refused with `QRK-FUZZ-003` and exit 2. Before, 0 or a negative budget sent no probes
  and read as a clean API.
- The merged sensor view, notifications, Trends and the dashboard per-scan views now read the console's
  `scan.tls_designated_ports`, so a plaintext HTTP service on a designated port is "HTTP on TLS-designated port"
  there as in the per-scan report. Known limit: these surfaces use the console's current ports, not those of the
  config a scan ran with.
- A Kerberos target written as an IP address is no longer scanned with the address as its realm. The scanner asks the
  KDC under a placeholder realm, then reads the realm from the directory's rootDSE, and when neither names one it
  records a "realm unknown" coverage row that counts as a scan error. Measured against the chaos-lab Samba DC (the
  realm comes from the rootDSE) and against a KDC that names no realm with no directory (the realm-unknown row).
  Where the realm is found, an IP-address target can now show its encryption types. Measured offline on a model
  estate: a target that used to read principal-unknown and turns out to offer RC4 moves from 75 to 61; one that offers
  only AES stays at 75, and confidence rises from 82 to 100.
- The Kerberos LDAP leg has one hard deadline of `kerberos_seconds`, so a directory that answers a byte at a time
  cannot stall a target. Short-form numeric IPv4 targets (`127.1`, `2130706433`) and a backslash in a target or in
  `connectors.kerberos_probe_principal` (YAML and dashboard Settings) are refused before any traffic, and a KDC reply
  with bytes after the message is reported as an unrecognised reply.
- A Kerberos target whose realm cannot be found now counts as a scan error on every surface, as the release notes
  said. Before, the report called it a configuration entry "refused as invalid configuration (never probed)" and
  said it did not lower confidence, although QUIRK had sent it Kerberos and LDAP traffic and confidence did drop. The
  Kerberos phase now reads "ran", the "Connector skipped — configuration entries refused" finding no longer appears,
  and the row counts in confidence's probe-error rate and as one Trends outage. The readiness score does not move
  for one such target (it was already in the scan-error count); several in one scan can now lower confidence.
- The Executive page's merged **Skipped surfaces (not scanned)** list now names the sensor that skipped each surface.
  Before, a connector skip read only "db_scanner — failed or no target answered (segment dmz-east)", which did not
  say whose coverage it was.
- The dashboard Roadmap now shows the stored closure refusal (for example "Closure not computed: scan scope differs
  from the prior scan.") for a refused scan that stored no remediation items, the same sentence the report prints.
  Before, that scan read "Closure state was not computed for this scan." on the dashboard only.

### Security

- The six entries of the hardware firmware CVE catalog were checked again against their sources on 2026-12-23: each
  against its NVD record, and the Juniper entry against its CNA record as well. Nothing changed. The CMVP validated-modules
  cache was read again from CSRC on 2026-12-21 for all 53 certificates (see Changed), and the new FIPS 140-3 table was
  built from its NIST sources on 2026-12-21.

### Known defects

- The firmware CVE catalog has no Cisco IOS XE entries. Of the two Cisco IOS entries, NVD names no IOS XE release for
  one and lists the other only as 62 separate versions with no version range, so an IOS XE device gets no firmware CVE
  match.
- Merged, notification and Trends findings apply the console's current list of designated TLS ports, not the list a
  scan ran with, so a scan run under another config can be titled differently there than in its own report.

## [5.32.0] - 2026-12-10

Report Truth. The report, the dashboard and the CBOM now say the same thing about the same scan. Scores from this
release use scoring version 4.1 and are not comparable with 5.31.0 or earlier ones (see Changed). Until v5.33, use one
database per engagement (see Known defects).

### Added

- The chaos lab's hardware-compatibility SNMP agent now also serves an SNMPv3 user with authNoPriv security (SHA, no
  privacy), so the dashboard's `v3 authNoPriv` label on the Hardware page can be checked against a live agent. No
  service, port or profile was added.

### Changed

- The readiness score version is now 4.1 (`SCORING_VERSION` 4.1, "scoring v4.1 — not comparable with v4.0 or earlier
  scores"), so a score from this release should not be compared with one from 5.31.0 or earlier, including reports
  already generated. Two scoring rules changed for the same evidence (closed ports, liveness and other advisory rows
  are no longer scan errors, and a newly assessed area enters the score neutrally), and an open MEDIUM finding now
  limits the score to 95. The score curve, the weights and the existing ceilings are unchanged. Most other fixes
  below change what a scan records or which finding it raises, so the scores of some estates move, as the next
  thirty-one entries say. Unless an entry says otherwise, each example is measured on a two-endpoint estate: the
  changed endpoint plus one ordinary TLS 1.3 server. The first seventeen were measured before the twenty-eighth (a
  newly assessed area enters the score neutrally), which lowers most of those estates by 1 to 3 more points; the
  last three were measured at the end of this release.
- An ECDSA P-256 (or larger) SAML signing certificate is no longer reported as a weak CRITICAL key, so estates with
  one no longer have their readiness score capped by it (measured 31 -> 77 on a two-endpoint example); RSA keys
  below 2048 bits still score as before.
- A TLS server with an ML-DSA (post-quantum) leaf certificate is now recorded instead of failing with a scan error,
  and its certificate counts as post-quantum: the oqs-nginx lab moves from 97 to 100, and a mixed example from 76
  (77 on newer sslyze) to 84.
- A TLS certificate signed with MD2 or MD4 is now recorded and raises the HIGH "weak signature hash" finding instead
  of a scan error, which lowers the score of an estate that has one (measured 76 -> 63).
- A TLS endpoint where no version was negotiated but only TLS 1.0/1.1 is offered is now rated HIGH ("only legacy
  TLS versions offered") instead of LOW, lowering the score (measured 76 -> 62).
- SSLv3-only endpoints now count as legacy TLS in the score, so an SSLv3-only server no longer scores higher than a
  TLS 1.0-only one (measured 63 -> 62, now equal).
- DNSSEC algorithm 13/14 (ECDSA) zones are now rated quantum-vulnerable in the CBOM and in QRAMM's suggested
  Vulnerability Assessment answer, which can lower that suggestion (measured 4 -> 1 on a DNSSEC-only scan); the
  readiness score does not change.
- QRAMM's Vulnerability Assessment and Dependency Mapping suggestions now count Ed25519 SAML keys, ML-DSA leaf
  certificates and MD2/MD4-signed leaves, which previously left that practice "Indeterminate" when they were the
  only certificates seen; the readiness score does not change for Ed25519 SAML keys.
- Kerberos: weak encryption types (RC4, DES) were only counted on the dashboard, so the report's score ignored them.
  They now appear in the report and lower it the same way (RC4 only: report 76 -> 62; DES: report 76 -> 31; the
  dashboard stays at 62 and 31).
- Kerberos: AES-128 is no longer treated as a weak encryption type, so a domain controller offering only AES-128 and
  AES-256 has no Kerberos finding (report 76 -> 77, dashboard 62 -> 77).
- DNSSEC: weak or missing DNSSEC signing was only counted on the dashboard. It now appears in the report and lowers its
  score the same way (no DNSSEC: report 76 -> 63; RSASHA1: report 76 -> 31; DS mismatch: report 77 -> 63). A zone with
  both a key-signing and a zone-signing key on the same weak algorithm is now one finding, not two. NSEC exposure is
  now a MEDIUM on both surfaces and does not move the score.
- S/MIME: an undersized or weakly signed S/MIME certificate was not named as a finding on either surface, and the
  dashboard's finding list was empty for it. It is now a named HIGH finding on both and caps the
  score (77 -> 63 on both surfaces; an S/MIME RSA-1024 estate moves from 76 to 63). An expired S/MIME certificate is a
  MEDIUM on both and does not move the score.
- AD CS: ESC1-style template weaknesses, weak CA signature hashes and undersized CA keys are now named HIGH findings on
  both surfaces and cap the score (77 -> 63 on both).
- HTTP: an HTTP service beside an mTLS-required TLS endpoint on the same port is now an informational "mTLS required"
  note on both surfaces. The dashboard used to raise a HIGH "Unencrypted HTTP service" for that pair, so its score
  rises (61 -> 77 in the harness; 66 -> 84 for the lab fixture). An HTTP service alone on a TLS port is the HIGH "HTTP
  on TLS-designated port" on both surfaces, with the same score as before.
- TLS endpoints whose scan failed after a completed handshake used to lose everything the handshake observed. They now
  keep it: legacy TLS versions, expired or self-signed certificates and similar are findings beside a new MEDIUM "TLS
  capability enumeration incomplete", so those endpoints now lower the score on both surfaces (a TLS 1.0 endpoint 74 ->
  61; an expired certificate 74 -> 30).
- Broker: an endpoint that answers on several broker rows used to raise one weak-cipher finding per row on both
  surfaces. It now raises one per endpoint, so two such endpoints show 2 open HIGH findings instead of 4 and the score
  rises (50 -> 64 in the harness). The History tab and the Trends tab now report the same broker count. A scan records
  one broker TLS row per endpoint, so the Data-in-Motion page, the inventory and the endpoint counts list it once; when
  several broker drivers reached the same port, that row keeps the weakest TLS version, cipher suite and certificate
  any of them observed, so a weakness seen by only one driver is still a finding, whichever driver it was.
- HTTP: an HTTP service next to an mTLS-required TLS endpoint on the same port used to read as the HIGH "HTTP on
  TLS-designated port" on both surfaces when the TLS row was stored first, and the same happened when the mTLS
  rejection was stored as a scan error with no blocker. Both are now the one INFO "mTLS required" whatever the row
  order, so the score rises (61 -> 77 and 61 -> 76 in the harness). Likewise, an HTTP service beside a TLS endpoint
  whose handshake failed or timed out, stored as a scan error with no blocker, is now the one MEDIUM "TLS handshake
  blocked assessment" instead of an extra HIGH "HTTP on TLS-designated port" (61 -> 76); no scanner records that
  shape today.
- TLS: an ECDSA certificate key whose size was not recorded (stored as 0) no longer raises the HIGH "TLS certificate
  uses undersized ECDSA key". Like an RSA key of unknown size, it raises the MEDIUM "TLS certificate uses
  quantum-vulnerable ECDSA key", so the score rises on both surfaces (63 -> 77).
- Closed ports, hosts that did not answer the liveness check, a liveness check that fell back to a TCP connect,
  connectors that could not reach their targets and other advisory rows no longer count as scan errors, so they no
  longer lower the readiness score (20 closed ports: 71 -> 75 between releases, 71 -> 77 from this change alone). They
  still lower the confidence rating where they did before, and the liveness rows no longer produce "Informational
  protocol observation" findings.
- The scan-confidence formula is now version 2.4.0: because those rows are no longer scan errors, a scan with one
  unreachable connector rises from 85 to 100 confidence.
- A post-quantum (ML-DSA or SLH-DSA) bearer token is no longer counted as a weak token algorithm (76 -> 75 between
  releases, 76 -> 77 from this change alone, the same as having no weak token); RS256 and other classical algorithms
  still count.
- A scan from a host whose OpenSSL is too old to test for post-quantum key exchange no longer counts as having
  observed it. Such a scan now gets the "no post-quantum key exchange observed" ceiling and loses the post-quantum
  agility credit (98 -> 75 between releases; 100 -> 77 from this change alone). The evidence carries the new
  `pqc_probe_inconclusive_count` (schema 1.7.0).
- A server where the post-quantum probe found a hybrid key exchange is counted once, not twice: it is no longer
  reported as a failed handshake on the Certificates page, no longer halves TLS enumeration coverage (confidence 90 ->
  100, and the "Increase TLS enumeration coverage" roadmap item no longer appears), is counted once in the executive
  report and in key reuse. The score does not change.
- An endpoint that offers only TLS 1.0 or 1.1 now gets the "Disable legacy TLS versions" roadmap item, which it was
  missing because the item counted LOW findings and such an endpoint is a HIGH. Its estimated lift is small (1 point)
  because it does not yet model removing the HIGH.
- The EO 14412 burndown now counts observed classical key exchange (TLS 1.2 key exchange, TLS 1.3, SSH key exchange
  from ssh-audit) under key establishment. A server's post-quantum probe row no longer decides its bucket. The score
  does not change.
- A DNSSEC zone whose nameserver answers SERVFAIL, REFUSED or NXDOMAIN to the DNSKEY query is no longer reported as an
  unsigned zone with a HIGH "DNSSEC: NONE". It is recorded as a target that did not answer (63 -> 75 between releases
  for a lone failing zone; 63 -> 73 when another zone answered, where the failing zone still counts as one scan error
  and confidence drops from 100 to 78). This applies to new scans; stored rows keep their finding until re-scanned.
- A Redis, AMQP or TLS port is no longer reported as "Plaintext Kafka listener detected": the probe now needs a Kafka
  ApiVersions reply (63 -> 75 between releases, 63 -> 77 from this change alone). A TLS port is likewise no longer
  reported as "Plaintext AMQP listener detected" (same numbers). New scans only.
- QRAMM: changing an answer's value after scoring, without changing how many questions are answered, now marks that
  dimension and the overall score stale on the Scorecard and in print (scores saved before this release keep the old
  count-only check until recalculated).
- Adding the first result for a domain that was not yet assessed (identity, data at rest or data in motion) no longer
  raises the readiness score: a clean domain is neutral and a weak one lowers it. The three endpoint domains set the
  score and each other domain can only subtract its own shortfall. Most estates move down by 1 to 3 points (an
  ordinary TLS 1.3 server 77 -> 75; the reference ladder 78 -> 74, 46 -> 42, 24 -> 19). Estates capped by a CRITICAL
  finding with a weak identity domain can move up by 1 (33 -> 34). This is one of the changes that make the score
  version 4.1.
- An open MEDIUM finding now limits the readiness score to 95, which is still EXCELLENT. A scan that would otherwise
  score 96 to 100 reads 95, with the reason "N open MEDIUM finding(s) — score limited to 95 (computed C)"; a score
  of 95 or below is unchanged, so no rating changes. The oqs-nginx lab (an ML-DSA leaf certificate from an untrusted
  CA plus a hybrid post-quantum key exchange) moves from 100 to 95, and so does an RSA-2048 server with a certificate
  from an untrusted CA and a hybrid key exchange.
- Every dashboard score for a scan now uses the calibration (profile and calibration overrides) that scan ran with:
  the headline, scan history, both sides of Compare, the Trends page and its timeline, and the scheduled-scan
  notification. Before, each surface chose its own: the headline used the newest report's profile without its
  overrides and the others used balanced, so one scan could show several numbers (measured: a scan run as strict
  with overrides that scores 23 read 28 on the headline and 30 everywhere else; it now reads 23 on every surface). A
  scan stored before this release has no recorded calibration: it is scored with its dashboard job's profile, or
  balanced, and the page says "Calibration not recorded for this scan; scored as <profile>."
- A merged (multi-sensor) score now uses the console's calibration as configured when the merge ran, for the overall
  score and every segment, and records it with the merge; `quirk sensor merge` and the automatic merge both do this.
  It used to be balanced whatever the console was set to (the same scan merged under strict with overrides: 30, now
  23). Merges recorded before this release are scored balanced and say that the calibration was not recorded.
- Stored scans are re-read through the current rules, so the Kerberos, DNSSEC, S/MIME, AD CS, HTTP, post-handshake,
  broker and ECDSA changes above also apply to scans stored before this release: the score shown when such a scan is
  opened can differ from the score saved with it, while reports already generated keep their numbers. One change
  applies to new scans only: AD CS ESC6 (Subordinate CA EKU) rows stored as HIGH read as MEDIUM now.
- The liveness, bearer-token, old-OpenSSL, post-quantum probe row, legacy-TLS roadmap, burndown, neutral-entry and
  MEDIUM-limit changes above are read at query time, so a scan stored before this release reads differently when its report or
  dashboard page is rebuilt (its saved score is unchanged). The DNSSEC, Kafka and AMQP fixes are in the scanners and
  apply to new scans only: stored "DNSSEC: NONE", "Plaintext Kafka listener detected" and "Plaintext AMQP listener
  detected" rows keep their HIGH until the target is re-scanned.
- AD CS: the "Subordinate CA EKU" (ESC6) template signal is now MEDIUM instead of HIGH, because it is a partial signal
  of the weakness, not the weakness itself.
- The report no longer emits an informational "Informational protocol observation" finding for each closed port; the
  dashboard now shows a scan-error finding for every protocol that errored, plus the SSH quantum planning advisory
  and the "Unknown open service" finding the report already had, and the MEDIUM and LOW findings the report already
  had. None of these changes the score.
- The dashboard's "Quantum-vulnerable algorithm: ..." finding title is replaced by the report's "TLS certificate uses
  quantum-vulnerable ... key" title. The new title has a different finding fingerprint, so a ticket opened for the
  old dashboard title for those rows is not matched to the new finding.
- SAML and JWT identity findings are no longer emitted for endpoints whose scan errored; the scan error itself is the
  finding for those rows.
- S/MIME and AD CS findings name the certificate's subject, so S/MIME user distinguished names now appear in report
  and dashboard deliverables (control characters removed, never in a finding title).
- Stored scans keep the fields they recorded until the target is re-scanned. A score re-derived from stored rows picks
  up the SAML P-256 and legacy-TLS changes at once; an ML-DSA or MD2/MD4 scan error, or a SAML key stored as `UNKNOWN`,
  keeps scoring as before until a re-scan. Reports already generated keep their numbers.
- On the dashboard, a TLS endpoint with no negotiated version and only TLS 1.0/1.1 offered now shows the HIGH "Legacy
  TLS version:" finding with the version inferred from the offered list (for example "Legacy TLS version: TLSv1.1")
  instead of the LOW "Legacy TLS versions offered alongside TLS 1.2+". The new title has a different finding
  fingerprint, so a ticket opened for the old dashboard finding is not matched to the new one. The report's title for
  the same endpoint changes from "Legacy TLS versions allowed (TLS 1.0/1.1)" to "Only legacy TLS versions offered (no
  TLS 1.2+)", which keeps the same fingerprint.
- README's What's New section is now a pointer to this CHANGELOG and the release notes, followed by a list of the
  known defects that are still open.
- The Report Interpretation guide now documents the hardware migration-window column per surface: the HTML report
  column (the PDF is a print of it), the DOCX advisory note, the `remediation` strings in `GET /api/scan/latest`, and
  the dashboard tables that do not show it.
- Every failed scheduled run now records a reason, `<label>: <detail>` (for example `scan-config-unreadable: ...` or
  `scan-exit-2`), with the detail scrubbed by `safe_str` and the reason cut at 500 characters. The dashboard Schedules
  page shows it in a tooltip on a failed run's badge (on hover or focus), and `GET /api/schedules` returns it as
  `last_run_failure_reason`, null unless the latest run failed. The Operator's Guide lists the labels.
- The release process no longer uses towncrier. Each release's CHANGELOG section is written by hand and checked by a
  test, and the `towncrier` development dependency and its `pyproject.toml` configuration are removed. Installed
  packages are not affected.
- `cryptography` is now capped below 51. A fresh install could resolve cryptography 51, which deprecates the DSA
  API that dnspython calls, so every `quirk` command printed four deprecation warnings on stderr. The cap keeps the
  50.x line that CI tests and will be lifted in a later release.

### Fixed

- The report now lists Kerberos and DNSSEC weaknesses, S/MIME and AD CS weaknesses, and the MEDIUM and LOW findings the
  dashboard Findings page shows, so both surfaces list the same findings for the same scan; the Identity cards show
  the S/MIME and AD CS findings, and broker findings appear under the protocol filter.
- DNSSEC algorithms 13 and 14 (ECDSA P-256 and P-384) are now rated quantum-vulnerable in the CBOM and on every
  surface that uses the algorithm classifier, and the other DNSSEC public-key algorithms are rated quantum-vulnerable
  instead of unknown. Sized certificate key names such as `ECDSA-256` or `RSA-8192` are no longer "unknown".
- A P-256 or P-384 SAML IdP certificate no longer raises CRITICAL "Weak SAML signing certificate". An RSA key under
  2048 bits still does, and an elliptic-curve key under 256 bits is now HIGH. Ed25519 and Ed448 SAML keys are named
  instead of `UNKNOWN`.
- An ML-DSA or SLH-DSA TLS leaf certificate is recorded with its key, signature and expiry instead of a scan error,
  and earns the post-quantum certificate credit.
- A TLS leaf signed with MD2 or MD4 raises the weak-signature-hash finding instead of a scan error, and Ed25519 and
  Ed448 certificate signatures are named instead of "unknown".
- The "SSH quantum planning advisory" now appears only when the offered key exchange is classical-only or was not
  observed. A server offering a hybrid post-quantum key exchange such as `mlkem768x25519-sha256` gets no advisory,
  whatever its host key. Without ssh-audit the advisory still appears and says the key exchange was not observed.
- A TLS endpoint that offers only legacy versions is HIGH even when no version was negotiated, and SSL-only endpoints
  count as legacy TLS.
- The report narrative and finding storyline match algorithm keywords as whole words, so "HTTP on TLS-designated
  port" no longer gets the DES legacy-cipher text.
- CMVP certificate 4885's curated vendor now reads ZPE Systems, as the NIST record does.
- The report no longer lists "mTLS required" twice for an HTTP service beside a TLS endpoint that refused the handshake
  for lack of a client certificate, and an HTTP service beside a TLS endpoint whose handshake failed is one "TLS
  handshake blocked assessment" instead of two. When an HTTP finding is retitled this way, its description now
  describes the TLS endpoint instead of plaintext HTTP, and the dashboard lists it under TLS.
- The dashboard Findings page no longer shows an "Informational protocol observation" for a scanner or connector that
  was skipped (optional extra or tool not installed, configuration refused, no target answered). Those stay coverage
  gaps, listed under Coverage Gaps in the report and on the dashboard's coverage views.
- When several rows at one host and port yield the same finding, for example AD CS CA and template lookups that both
  failed, or two undersized RSA keys of different sizes, the dashboard shows it once, as the report does: it uses the
  report's own rule (same title and same report recommendation).
- The finding detail view now resolves the HTTP finding the Findings list shows for an HTTP and TLS pair on one port,
  whatever order the rows were stored in.
- The "TLS capability enumeration incomplete" description no longer says the certificate was observed: the finding
  can also follow a certificate that failed to parse after the handshake, when it was not recorded.
- The CBOM no longer lists a protocol component for a post-quantum advisory row, a closed port, or a mail probe that
  was refused or timed out.
- Closed ports and hosts that did not answer the liveness check no longer lower the readiness score or appear as
  "Informational protocol observation" findings, and connectors that were skipped or could not reach their targets no
  longer lower the score. A skipped connector never scores higher than the same estate where the connector answered
  with nothing to report: the two now score the same.
- An ML-DSA or SLH-DSA bearer token (JWT or API token) is no longer counted as a weak token algorithm.
- An endpoint that offers only legacy TLS versions now gets the "Disable legacy TLS versions" roadmap item and its
  estimated lift.
- TLS and SSH key exchange now reach the key-establishment row of the EO 14412 burndown.
- The extra row the post-quantum probe records for a hybrid server is no longer counted as a failed handshake, a
  key-reuse member or a gap in TLS enumeration coverage, and an old-OpenSSL "probe could not run" row no longer counts
  as a hybrid detection.
- QRAMM notices when an answer's value changes after scoring, not only when the number of answered questions changes.
- A DNSSEC zone whose nameserver answers SERVFAIL (or REFUSED, NXDOMAIN or any rcode other than NOERROR) is no longer
  reported as unsigned.
- A Redis, AMQP or TLS port is no longer reported as plaintext Kafka (the probe needs a Kafka ApiVersions reply), and
  a TLS port is no longer reported as plaintext AMQP (the probe needs an AMQP Connection.Start frame or
  protocol-header reply).
- When the liveness check fell back to a TCP connect sweep for lack of raw-socket privilege, the HTML, DOCX and
  executive Markdown reports now say so ("Liveness pre-pass ran as a TCP connect sweep: no raw-socket privilege").
- The chaos lab's broker profile now runs Kafka on the ports its oracle describes (29092 plaintext, 29093 TLS); the
  Kafka service used to ignore its mounted configuration and listen on neither.
- The CLI technical report now shows the remediation burndown, or, when this scan could not be compared with the
  previous one, the reason instead of a burndown table.
- The dashboard Roadmap page shows the reason a scan's closure could not be computed instead of a burndown table, and
  says "Closure state was not recorded for this scan." for scans stored before this release.
- Key reuse counts each endpoint once: an endpoint recorded twice in one scan, or also present in an earlier scan, no
  longer forms a key-reuse cluster with itself, and the report's key reuse covers only the reported scan. One limit
  remains: an endpoint recorded once by IP address and once by hostname still counts as two.
- `quirk.validate` no longer reports "intelligence.roadmap must be a list" for the intelligence file every scan
  writes: it accepts the roadmap object the scan writes, and still the older list.
- The merged view now lists the surfaces sensors skipped (for example a database connector that could not reach its
  targets) and names sensors whose version does not report them. Sensors push those rows in push schema 1.2.0 (1.1.0
  pushes are still accepted); the rows never count as endpoints and do not change the score.

- One failing schedule no longer stops `quirk scheduler run`. The daemon records that schedule's run as failed with a
  reason, logs an ERROR, carries on with the other schedules and tries the failed one again at its next scheduled
  time. A database error while recording that failure, or during a whole check, is logged and the next check still
  runs. A `--scan-config` that cannot be loaded at start-up now logs a WARNING, and each due schedule records a failed
  run until the file is fixed. A schedule with no target and no `--scan-config`, or an unreadable server config, also
  fails once per scheduled time. A scan config that gains a field written twice after start-up still records a failed
  run on every 60-second check while the condition lasts.
- `quirk sensor enroll` refuses an existing `sensor.yaml` that has the same field written twice (`QRK-CONFIG-005`,
  exit 1) and leaves the file as it is, instead of replacing it with a fresh enrollment. A `sensor.yaml` that is
  malformed in any other way is still replaced.
- CMVP coverage for 11 FIPS 140-3 certificates now matches their NIST CSRC Approved Algorithms lists, so the CMVP
  column in reports changes for those modules. Before, ECDSA was wrongly listed for certificates 5034 and 5036, KAS
  for 5263, and KBKDF for 5263, 5270, 5238 and 4718; SHA-3, CVL, KTS, KDA, EdDSA, KAS, KBKDF and TripleDES are now
  listed where CSRC publishes them.
- An SNMPv3 agent that refuses every requested value, for example a user that requires privacy asked without it, or
  a user whose view hides the system values, is no longer reported as a working v3 session. The probe now counts the
  refusal as a failed v3 attempt and falls back as configured, so the Hardware page no longer shows a `v3 <level>`
  label for that host. A host that answers some of the values is still shown as a v3 session, and a security-level
  mismatch is no longer relabelled as a plain v3 failure when later values are refused.

### Security

- Error text that contains an AWS access ID (`AKIA` or `ASIA` followed by 16 upper-case letters or digits) is now
  replaced by the exception class name wherever `safe_str` is used (log lines, stored scan errors, notification
  delivery records and scheduled-run failure reasons), as other credential-shaped messages already were.
- Sensor result ingest is hardened for pushed and imported results. Upgrade the console and sensors in either order; no re-enrollment is needed.
- The URL allowlist's check for the console's own address now covers more of the addresses the console answers on.
- The six catalogs with a review cadence of 90 days or less were checked again against their sources: the QRAMM model,
  the CMVP validated-modules cache and the EO 14412 post-quantum deadline catalog on 2026-12-09, the SNMP vendor
  catalog on 2026-12-09 and 2026-12-10, and the hardware post-quantum catalog and the hardware firmware CVE catalog on
  2026-12-10. Only the CMVP algorithm lists changed (see Fixed); the Juniper entry's source link now points to the
  vendor's new documentation site.

### Known defects

- A scan's report (HTML, PDF and DOCX) and the dashboard's Hardware tab, print view and Export PDF list every hardware
  device recorded in the database, including devices found by other scans and other engagements, even for a scan
  that found no hardware. Until this is fixed in v5.33, use one database per engagement (set `output.db_path` in each
  engagement's configuration).

## [5.31.0] - 2026-12-06

Settings Truth. This release makes what the dashboard and `config.yaml` say match what a scan does: a Server
Settings page for the server-wide settings, New Scan and Clone that carry the whole scan configuration, YAML keys
that were read and ignored now taking effect, per-scan report downloads, a Health Check page, and bare `quirk`
starting the dashboard. The readiness score formula is unchanged. A scan can still read differently from 5.30.1
because `enable_nmap` and `enable_codesign` in YAML now take effect, hardware fingerprinting sends SNMP only when
`enable_snmp` is on, and two Cisco IOS entries in the firmware CVE catalog now match more releases.

### Added

- Dashboard Server Settings page (`/settings`, `DASHBOARD-015`), a new last sidebar item. With an API token configured it
  shows, edits and clears eight server settings with a source badge on each (environment, admin page, config.yaml or
  default), asks for confirmation before a loosening change, and lists the last 50 changes. The settings are the trusted
  targets and the internal-target switch, the broker and JWKS probe switches, hardware history and hardware drift event retention
  days, `remediation_aliases`, and lifecycle notifications (environment-variable names only, never secret values).
  Values from the page take effect in dashboard jobs and in config-less scheduled scans; the layering is environment, then the
  page, then `config.yaml`, then the default. With no token the page refuses and shows why. A `config.yaml` that
  cannot be read, while the page holds values, fails closed with 503.
- New Scan has Additional IPs and Exclude fields, a Report details section (assessment name, owner, time zone, crown
  jewels and data classification), the Kerberos probe principal, Code Signing target, search base and timeout fields,
  and an OpenAPI Spec control that takes an uploaded file (up to 5 MiB, read when you press Run Scan) or a URL whose
  host is one of the scan's own targets. There is still no way to type a server path.
- Clone on Scan History now restores the whole scan configuration (ports, connectors, Advanced, include and exclude,
  report details, OpenAPI URL) from the new `GET /api/jobs/{id}/config`, which never returns credential values or an
  uploaded spec. New Scan also remembers the last port scope you submitted.
- A parity gate (`tests/test_config_parity_gate.py`) that lists every `config.yaml` key and requires it to be set from
  New Scan, set from the Connectors panel, set on the Server Settings page, or listed as `config.yaml`-only with a
  reason in `docs/configuration.md`.
- Per-scan report downloads. Each row on Scan History has a `Reports` button that opens a dialog listing that scan's
  HTML, PDF, DOCX, CBOM (JSON) and CBOM (XML) files, with the reason shown beside any format that is not available.
  The Executive page download buttons now follow the scan selected there instead of always serving the newest scan.
  The new `GET /api/scans/{scan_id}/reports/manifest` and `GET /api/scans/{scan_id}/reports/{fmt}` routes serve a scan's
  own files. A report set is served only when the database knows the scan, and `latest` now means the reports of the scan the
  Executive page shows, looked up across dashboard jobs, scheduled runs and the configured output directory, not only
  the last job.
- A Health Check page (`/health`, the sixteenth sidebar item) that runs the ten `quirk doctor` checks on the server and
  shows each as Pass, Warning, Fail or Informational, with a `Run Health Check Again` button. It reads the new
  authenticated `GET /api/doctor`. The terminal `quirk doctor` output is unchanged.
- `quirk wizard`, the guided terminal scan setup that bare `quirk` used to start (see Changed below).
- A CLI triage gate (`tests/test_cli_triage_gate.py`, registry in `quirk/cli_triage.py`) that lists every top-level
  subcommand as dashboard, partial or CLI-only, checks the claim against the dashboard routes, the operators guide
  table and the master ledger, and fails when a new subcommand is added without a disposition.
- The hardware findings in the dashboard scan API (`hardware_findings` in `GET /api/scan/latest`) carry
  `is_partial_scan`, which is true for a device row written by a scheduled hardware check-in rather than a full scan.
  A row stored before the column existed reads `false`.
- Every entry in the hardware PQC catalog now records `doc_ids`, a document identity that does not depend on the
  source URL (a vendor KB or doc number, a specification version, or a recorded title), so a moved vendor page can be
  found again. The hardware staleness gate (`tests/test_hardware_staleness.py`) fails when an entry has none or uses an
  unknown scheme.

### Changed

- The `zstandard` dependency (sensor payload compression) now has an upper bound, `<0.27`, so a future 0.x release
  cannot change underneath an installed QU.I.R.K.; 0.26.0 is allowed and tested.
- Bare `quirk` now starts the dashboard (`quirk serve`) when run in a terminal, and prints usage and exits 2 when no
  terminal is attached. The guided setup moved to `quirk wizard`. Migration: replace bare `quirk` in scripts with
  `quirk wizard` (interactive) or `quirk --config FILE` (unattended). Cron jobs, Task Scheduler entries and other
  unattended callers of bare `quirk` now exit 2 instead of silently scanning with empty wizard defaults, so a
  scheduler that relied on the old behaviour will report a failed run until it is changed. The same refusal now covers
  every invocation without `--config` that would reach the wizard: `quirk --quiet`, `--verbose`, `--profile` and
  `--targets-file` with no terminal attached print "No --config given and no terminal attached, so nothing was run."
  with usage and exit 2, instead of running silently on the wizard's defaults. On a terminal they are unchanged.
- YAML `connectors.enable_nmap: true` and `connectors.enable_codesign: true` now take effect. They were read and
  ignored. A scheduled scan or CLI run whose config carries either key will now start nmap discovery or the code-signing
  inventory, which can add scan time and LDAP traffic. An explicit `--discovery` or `--inventory-code-signing` on the
  command line still wins over the YAML. To keep the old behaviour, set the key to `false` or remove it.
- Dashboard jobs now inherit the server's `remediation_aliases`, the broker and JWKS probe switches and the hardware
  retention days, whether they were set in `config.yaml` or on the Server Settings page. Before, a dashboard job
  carried none of them.
- The Connectors panel no longer offers switches for nmap, recurring OT/ICS or authenticated mode, because none of the
  three changed a dashboard scan. An older saved payload that still sends one is accepted, the key is dropped, and one
  warning naming the key is logged. The nmap checkbox on New Scan is unchanged, and the YAML keys keep their meaning
  (see the first entry).
- A duplicate key in a YAML config now refuses to load, at every level, with `QRK-CONFIG-005` naming the key path and both
  line numbers. Before, the last block won silently. To fix it, merge the two blocks into one. This is the mistake in which
  a first `connectors:` block with `enable_container: true` was dropped by a second
  `connectors:` block, so the scan produced no CONTAINER rows and no message. Every operator YAML loader is now strict,
  so a duplicate key in the dashboard server's `config.yaml` makes job submission and preview return 503
  `DASHBOARD-014` until it is fixed.
- Profiles no longer overwrite scan values you set explicitly (`quick`, `standard` and `deep` keep an explicit
  `ssh_concurrency` and the like). Values you did not set are unchanged. `--safe-mode` still clamps.
- A custom port scope sends nmap exactly the ports you listed (plus 502 when Modbus is enabled).
- Lifecycle notifications use the scan config's `notifications:` block when it has one, and otherwise fall back to
  `QUIRK_CONFIG_PATH`.
- The Server Settings page shows the `config.yaml` notifications block only when `QUIRK_CONFIG_PATH` is set, which is the
  file the scheduler actually reads. Before, the page could show notifications from a file the scheduler ignored.
- A `config.yaml` retention value outside 1 to 3650 days no longer reaches dashboard jobs. It falls back to the default
  and logs a warning naming the key only.
- Hardware fingerprinting now sends SNMP only when `connectors.enable_snmp` is on. Before, the fingerprint step probed
  SNMP on every host it could not identify, and walked bridge ARP tables, whether or not `enable_snmp` was set. The
  scheduled hardware check-in now skips `snmp` devices when `enable_snmp` is off. To keep SNMP identification, set
  `enable_snmp: true` (or pass `--enable-snmp`).
- The hardware tier years are now labelled as QU.I.R.K.'s own PQC migration planning windows. The years 2030 and 2033
  are QU.I.R.K. planning targets, not NSA CNSA 2.0 deadlines, and no report, API value or dashboard text attributes
  them to CNSA 2.0 any more. The HTML report's hardware table column is now "Planning Window" (it was "CNSA 2.0
  Timeline"), and the HTML and DOCX advisory note says "Planning windows are QU.I.R.K. targets, not NSA CNSA 2.0
  deadlines." For API consumers, the `remediation` value of a hardware finding changed: Tier 2 is now "Firmware upgrade
  2030–2033" (was "Upgrade firmware 2030-2033") and Tier 3 is "Monitor; re-evaluate 2033+" (was "Accept + monitor,
  re-evaluate 2033+"); Tier 1 "Replace by 2030" and Tier N/A are unchanged. The unread per-device
  `cnsa_deadline` key in the report writer's internal hardware device list was removed.

### Deprecated

- The `scan.retry.*` keys and the dashboard retry fields have no effect and now warn by name at load. The dashboard no
  longer shows retry controls, and the API still accepts the old payload and ignores it. They will be removed.

### Fixed

- The Executive page download buttons with no scan selected now follow the scan the page shows (the latest complete
  scan, by scan time), not whichever report was rendered last, so a long or concurrent scan can no longer put another
  scan's PDF behind the score on screen. If that scan has no report files, every format is unavailable with "No report
  files were found for the latest scan on the server." rather than serving a different scan.
- `quirk doctor` and the Health Check page no longer fail on a path or detail that contains square brackets. A segment
  such as `[/etc]` used to raise an error (a traceback, or a 500 from `GET /api/doctor`) and a segment such as `[dev]`
  was silently dropped from the row.
- One failing check no longer blanks the Health Check report: that check shows Failed with "This check could not be
  completed because of an internal error." and the other rows still appear. A DNS lookup that hangs is no longer
  restarted on every run; a later run shows "DNS lookup timed out (an earlier lookup is still pending)".
- Bare `quirk` with no stdin at all (`quirk <&-`, `pythonw`, a windowed frozen build) now prints usage and exits 2
  instead of a traceback.
- Bare `quirk` now checks for `fastapi` as well as `uvicorn`, so a partly installed dashboard extra prints the
  INSTALL-002 hint instead of failing later.
- A hardware device whose firmware was checked against the curated CVE catalog with no match now reads "no CVE match in
  curated catalog" in the HTML, DOCX and PDF reports and on the dashboard. Before, the reports said "no CVE correlation
  attempted", which was false because the lookup had run. A device with no lookup still shows an em dash.
- A Modbus device that answered with an error response (`aborted_error_response`) now shows "Probe aborted" with the
  abort caveat, which now names error responses as well as anomalous ones. Before, the state printed as a raw value with
  no caveat.
- The CBOM no longer names a device with no recorded model `<vendor> None`; it reads `<vendor> Unknown`, and the
  `quirk:hw-model` and `quirk:hw-vendor` properties say `Unknown` instead of `None`.
- The PDF report now prints the Hardware PQC Advisory expanded, so its device table (model, host and CVE ids) is in the
  PDF. Before, the advisory printed as a collapsed heading with no rows. The interactive HTML report keeps it
  collapsed.
- The dashboard Hardware page marks a device row written by a scheduled check-in with a "Check-in" badge, and its CVE
  cell shows "no CVE match in curated catalog" after a lookup with no match.
- The dashboard Hardware page no longer crashes on a lifecycle drift event whose type or direction it does not know; the
  row shows the raw value instead.
- `quirk cve status --format json` now judges its `verdict` by the same date as its exit code, including when the
  date is overridden. Before, the JSON could say FRESH while the command exited as stale.
- The DNSSEC, SAML and Kerberos timeout slots in `scan.timeouts` are now read and bound their scanners (DNSSEC and SAML
  per target; Kerberos up to 4 times its slot per target). A SAML slow-drip peer and hostname resolution are still not
  bounded by the deadline.
- `targets.exclude_ips` accepts IPv4 and IPv6 CIDR ranges and hostnames on every discovery path. Before, a CIDR entry
  excluded nothing, silently.
- `remediation_aliases` now apply when a scan is compared with its prior scan (closure and burndown), and are validated
  once at load (one hop, with chain, cycle and self-map warnings). They do not apply to Trends yet.
- Unknown keys under `scan.timeouts` now warn instead of being ignored.
- Saving notifications on the Server Settings page (`PUT /api/settings`) now returns 422 for an incomplete or mistyped
  channel: a wrong value type, `smtp_port` outside 1 to 65535, `timeout_seconds` outside 1 to 600, a channel missing a
  required field, or a block the dispatcher would not accept. Before, such a block was saved, and the dispatcher then
  ignored it and fell back to `config.yaml`.
- Dashboard job submission and the effective-config preview now return 503 `DASHBOARD-014` when the server settings
  cannot be resolved, instead of dropping the admin values from the job without a message.
- Clone on Scan History drops credentials embedded in URLs (`user:pass@host`) from the restored form and shows the
  credentials notice. Before, a masked value could be resubmitted as the username.
- Fingerprint SNMP and the bridge ARP walk now use the configured SNMP community (`connectors.snmp_community`, then
  `QUIRK_SNMP_COMMUNITY`, then `public`). Before, both always sent `public`, so a device with a custom community was
  reported as silent.
- The bulk SNMP sweep no longer stores a row for a host that does not answer SNMP. It now also updates devices that
  fingerprinting found earlier (every row of the host) and saves the update, where before the update was lost. SNMP-only
  rows now get a PQC tier, and the sweep writes an `snmp_scanning` phase record, so the coverage table shows whether SNMP
  ran, was disabled, had no targets or lacked the `[hw]` extra.
- An SNMPv3 `authNoPriv` success is now labelled `v3 authNoPriv` (reports, dashboard and DOCX) and records only the
  protocols that were negotiated. Before, it was labelled `v3 noAuthNoPriv`. Rows stored by earlier scans keep their
  old labels; there is no backfill.
- Check-in rows now get an end-of-life date and a tier, as full scans do. A database that already holds `Tier N/A`
  check-in rows may record one tier-crossing event while the comparison window refills.
- Modbus and BACnet fingerprint probes now run once per host and kind, never overlapping, including when several devices
  share a host. Before, two devices on one host could probe it at the same time.
- The hardware firmware CVE catalog's Cisco IOS ranges for CVE-2017-12240 and CVE-2016-6382 now include the 15.6
  releases NVD lists as affected; before, both ranges stopped below 15.6. Known limitation: version-ranged matching
  uses firmware read by the Modbus or BACnet probes, so a Cisco device found by SNMP, SSH or HTTP carries no firmware
  version into CVE correlation yet and does not match these entries. That gap is tracked for a later release.
- Chaos lab: the core scan config (`scan-configs/config-lab-core.yaml`) now reaches all ten core services, the
  lab READMEs, oracles, the chaos-lab guide and the UAT steps name only commands and flags that exist, the lab
  README counts every profile, and the segmented-network and distributed commands carry the real Docker Compose
  project.

### Security

- Notification environment-variable names set on the Server Settings page or through `/api/settings` must start with
  `QUIRK_NOTIFY_`. Any other name, such as `AWS_SECRET_ACCESS_KEY`, is refused with 422, so the admin layer cannot be
  used to make the server read an unrelated secret into a notification. A `notifications:` block in `config.yaml` is
  unaffected.
- An uploaded OpenAPI spec can no longer use YAML aliases (`&anchor` and `*alias`); the upload is refused with 422, and
  a spec whose `$ref` chain refers back to itself is a 422 instead of a 500. Before, a small alias-expansion file
  could hold a worker at full CPU on `POST /api/jobs`. To upload such a spec, expand the aliases or upload it as JSON.
  Plain anchors that are never referenced still parse.
- Values in the `notifications:` block of `config.yaml` are filtered before the Server Settings API shows them or the
  audit log records them: environment-variable fields must be names, strings lose any `user:pass@` URL userinfo, and
  unknown or nested values are dropped.
- The hardware firmware CVE catalog was re-verified against NVD on 2026-12-06.

## [5.30.1] - 2026-12-04

This patch ships the 5.30.0 follow-up fixes and makes the sensor push carry the full per-endpoint evidence. A scan
on unchanged data keeps its readiness score; the scoring and evidence logic was measured to give the same score and
category scores as 5.30.0 on the same stored rows. Confidence formula 2.3.0 can raise or lower confidence for the
same data, because a broker API outage now counts once instead of twice and a configuration refusal no longer counts
as an unreachable probe error. On a console fed by sensors, evidence, findings, category scores, readiness score and
confidence now match what each sensor saw locally. Previously the console dropped the probe and scan errors the
sensor recorded and showed zero, so after upgrading its error rates rise to the sensor's real rate, fewer endpoints
count as assessable and confidence is lower. This is the console now seeing errors it used to drop, not a
regression. On the data measured the readiness score moved by at most a point and the certificate and component
inventory was essentially unchanged.

### Fixed

- The dashboard answered every request with HTTP 500 on a fresh install made on or after 2026-12-04, including a fresh
  5.30.0 install. FastAPI's built-in telemetry breaks with opentelemetry-api 1.46.0, which FastAPI installs with no
  upper bound. The `dashboard` extra now caps opentelemetry-api below 1.46. To repair an existing 5.30.0 install
  without upgrading, run `pip install "opentelemetry-api<1.46"`.
- Broker scans on a broken sslyze install now record a `scanner_error` row, and the dashboard shows those rows gray
  as Skipped instead of red as Failed. One broken sslyze install is now classified one way across email, broker and
  TLS scanning, so its effect on confidence and Trends no longer depends on which scanner met it.
- A broker API outage now counts once in confidence and in Trends instead of twice.
- A configuration refusal (a malformed Kubernetes cluster entry or a refused source URL) no longer counts as an
  unreachable probe error or as a Trends outage. This shifts Trends weights across this release: a scan that
  recorded such a refusal now weighs less in the outage trend than it did under 5.30.0.
- The `schedule`, `scheduler`, `export` and `ticket` commands default to the canonical database, not a stray
  `./quirk.db`, so a read-only `quirk schedule list` no longer creates a second database that makes `db migrate`
  and the dashboard refuse with "Multiple QU.I.R.K. DBs found".
- Database connector rows whose client library failed now say so instead of reporting a connection error.
- The sensor push carries each endpoint's scan error, error category, service detail and sslyze fallback marker, and
  it pushes error-only rows such as a broker scanner error or a refused configuration. The console used to count
  those rows as clean assessable endpoints and lose the probe error.
- The sensor push carries every endpoint's full protocol data: SSH key exchange, TLS enumeration and every scanner's
  JSON payload, so the console report matches the sensor's own.

### Changed

- Upgrade order: upgrade sensors and the console together. A 5.30.0 sensor pushing to a 5.30.1 console still ingests,
  with its rows missing the new fields until that sensor upgrades. Existing console rows refresh on the next push.
- The sensor push envelope schema moves to 1.1.0. The change is additive: absent fields are omitted from the wire.
- Confidence formula version moves to 2.3.0 for the reason above. The evidence schema stays 1.6.0.
- `quirk sensor push` and `quirk sensor export-results` stop with exit code 6 before any network or file write when the envelope
  is over the console's limits (10 MB compressed, 20 MB decompressed). Real scans measured far below this: the
  largest single scan used 3.4% of the decompressed limit. Container-image rows are about 14 KB each, so a fleet
  with more than roughly 1,400 container rows in one push is the first to reach it.

## [5.30.0] - 2026-12-02

Operator Path Truth. This release makes the connectors, source and container scanning, install and error hints,
packaging and the release tooling do what they say, adds sslyze 7 support, and removes every private key from the
chaos lab. A scan on an install that already worked keeps its readiness score. The confidence ceiling changes (see
Fixed), and a one-time scope-signature change applies to installs with the `[hw]` extra.

### Security

- The chaos lab no longer ships any private key. Every key and certificate the lab needs is generated at bring-up by
  one generator (`./lab.sh certs`, run automatically by `./lab.sh up` and `./lab.sh all`), and a test now fails the
  build if a parseable private key is ever tracked under the lab again. Keys that were published in earlier
  releases are not trusted by a freshly generated lab; treat them as public. The lab Certificate Authority is now
  named `ChaosLab-RootCA`.
- Dashboard dependencies are refreshed (react-router, lodash, vite and others), the test runner moves to vitest 4,
  and `npm audit --omit=dev` reports no vulnerabilities. Three advisories that only reach a development-only
  accessibility test harness, and have no compatible fix, were reviewed and dismissed as tolerable risk.
- The gRPC chaos-lab service is built on gRPC v1.83.2.
- The hardware firmware CVE catalog was re-verified against NVD on 2026-12-02.

### Added

- `connectors.pg_scanner_database` (YAML and the New Scan form; default `postgres`) sets the PostgreSQL database
  the scanner connects to.
- A missing `[hw]` extra is advised for SNMP, Modbus and BACnet, and the dashboard shows the matching install hint.
- On sslyze 7 the TLS scan also records the server's supported key-exchange groups, including post-quantum hybrids
  such as `X25519MLKEM768`, as stored evidence. The score does not change in this release.
- Source scanning runs a bundled crypto ruleset for Python, Go and Java offline. Source rows carry bundled rule ids
  of the form `quirk.<lang>.<family>[.<algo>]`.

### Changed

- sslyze 7 is now supported alongside 6.x (`sslyze>=6.2,<8`). On Python 3.11 and later pip resolves sslyze 7 with
  cryptography 50; on Python 3.10 it resolves sslyze 6.3.1. The classical curve list is identical on 6.x and 7.x.
- Chaos lab: `./lab.sh certs` also generates the broker, postgres-tls, redis-tls and kafka-tls certificate pairs, and
  the generated postgres-tls key is mode 0600 so PostgreSQL accepts it.
- The `[db]` extra requires `PyMySQL>=1.2.4`. semgrep 1.187.0 is the tested version, pinned in CI.
- `scope_signature.extras_present` now lists `hw` for installs that have the `[hw]` extra. This is a one-time
  scope-signature change for those installs.
- The database phase checks for targets before drivers.
- `install.ps1` enrols with the console-issued id, copies the scan config next to `sensor.yaml`, and registers the
  scheduled task with `--scan-config`. A `-KeepConfig` reinstall reuses the kept id and scan config, and a first
  install without them is refused.
- cloud-init installs the console into `/opt/quirk/venv` with no `--break-system-packages`, and the systemd unit
  starts `/opt/quirk/venv/bin/quirk serve`. This works on Ubuntu 22.04. Consoles installed the old way: see the
  deployment guide before copying the new unit.
- `docs/error-codes.md` is regenerated from the corrected error registry, and the brand guidelines cite only
  shipped evidence.

### Fixed

- An internal sslyze error no longer makes the TLS, email and broker scanners fall back silently. The endpoint
  records why in a new `sslyze_fallback` field (`api_error`, `error`, `no_connectivity` or `unavailable`; empty when
  sslyze produced the row) and the scan prints one WARNING per scanner family naming the count and the exception
  classes. A Kafka or RabbitMQ endpoint whose sslyze call raised an internal error now shows as an error row instead
  of disappearing. That row does not change the readiness score, and an explicit broker target whose only record is
  that row reads `scanner-error` in Scan Coverage (QUIRK's scanner failed, not the target). Databases from earlier releases gain the nullable `crypto_endpoints.sslyze_fallback` column on
  first open.
- Scan confidence is no longer capped at LOW by connectors that were skipped on purpose, such as a refused internal
  target or a missing optional extra or binary. The confidence ceiling now reads the probe error rate, which leaves
  those skips out; scans whose probes really failed (unreachable or timed-out targets) are still capped. Confidence
  formula 2.2.0; the evidence summary schema is 1.6.0, adding `probe_error` (count and rate, 1.5.0) and
  `motion_broker_scan_error_count` (1.6.0). Reports written
  before 5.30 have no `probe_error` and keep using `scan_error.rate`. Readiness scores do not change.
- Several weak keys published on one JWKS URL, and weak SAML certificates with distinct serials on one host and
  port, now count separately in Trends, Compare and notifications. Scan History and the report already counted them
  separately, so the numbers now agree on every surface. One certificate used for both signing and encryption still
  counts once, and findings stored by earlier releases do not show up as new. API: JWKS-key and SAML
  weak-certificate findings gain an optional `instance` field.
- Azure Key Vault scans now record one endpoint per key with its type and size. Keys are read through `get_key`,
  disabled keys are listed with a note, and per-key and vault-wide authorization failures are recorded. The New Scan
  Key Vault URLs field moved from the Azure Blob toggle to the Azure toggle, where Key Vault scanning actually runs.
- The CBOM records Azure Blob customer-managed and platform-managed keys as AES-256 and an unknown key source as
  unknown, instead of an unencrypted endpoint.
- One malformed GKE or AKS cluster entry is refused by name and the other clusters are still scanned.
- MySQL scans no longer fail with the PyMySQL 1.2.1 to 1.2.3 `is_auth_switch_request` crash, and a database
  client-library error is reported as `unexpected-response`, not unreachable.
- A scan no longer fails because the upstream source ruleset was withdrawn. A URL in `source_targets` is refused with
  "URLs are not supported; clone the repository and list the local directory in source_targets", and the interactive
  wizard asks for local directories. A source target whose semgrep output is only error entries now reads failed, not
  clean; one good target beside a failing one is partial, and an empty directory runs with zero findings.
- Install hints and skip reasons name real commands (`syft`, `pip install semgrep`, real extras), and a failure of a
  core dependency says to reinstall quirk-scanner instead of naming an extra. Missing-extra advisories fire only for
  the scanner that did not run, per cloud SDK and per database driver, and `--fuzz` no longer warns about the `[api]`
  extra when schemathesis is installed.
- Error hints and `quirk doctor` remediations name real headers, commands, config keys, routes and documents, and a
  test resolves every reference in every hint against the thing it names. The dashboard hint names `X-API-Key` or
  `Authorization: Bearer <token>`, doctor says `quirk serve` to start the dashboard, and the doctor database hint no
  longer says `quirk init` creates the database.
- No hint recommends `quirk compliance cmvp refresh` any more. CMVP refresh errors print their cause, detail and fix
  text, and a refresh that returns no modules no longer overwrites the bundled cache with an empty list and a fresh
  `last_verified` date: it writes nothing, exits 1, and says so.
- Code-signing, OIDC RS-family, SAML SHA-1 and RSA-keyed weak SAML certificate findings now carry compliance
  mappings, reused from the matching TLS certificate findings. The compliance title-join check runs strict.
- `quirk compliance status` honours `QUIRK_CI_STALENESS_OVERRIDE_DATE` like `quirk qramm status`, `quirk cve status`
  and `quirk compliance cmvp status`. With `--format json`, stdout stays valid JSON and the staleness warning goes to
  stderr.
- `--targets-file` help says the file replaces `targets.fqdns` and `targets.cidrs`, and keeps `targets.include_ips`,
  `targets.exclude_ips` and connector target lists.
- `quirk db migrate` with no `--db` now migrates the database the dashboard uses: `QUIRK_DB_PATH`, then
  `./quirk-output/quirk.db`, and an error when several legacy databases are found. It no longer creates an empty
  `./quirk.db`. A path that does not exist is refused with exit 2. `--dry-run` on an older database reports what would
  change without a traceback, a real run reports the columns it actually added, and a `--config` that cannot be
  loaded exits non-zero with the load error.
- A commit succeeds in a fresh public clone: the pre-commit gate skips its phase-archive check when the planning
  directory is absent and needs no PyYAML for an ordinary commit.
- `quirk sensor push` and `quirk sensor export-results` exit 5 and send, spool or write nothing when the local scan
  fails. The frozen Windows sensor's local scan now runs; it used to exit 2 on every run.
- The release tag-hygiene guard counts only tag-push release runs, the build stamp reads only QU.I.R.K.'s own
  checkout, and the release smoke harness bounds every command it runs. Score attribution reports a missing report
  score as FAIL instead of crashing, and `quirk doctor` reads config.yaml as UTF-8.
- The operator and installation guides no longer say sslyze caps cryptography below 47 for every install; the cap
  belongs to the sslyze 6.x line only.

### Internal / tests

- New content-scan gate for tracked private keys under the chaos lab, generator property tests, an sslyze 6/7 shim
  with tests for both result shapes, never-silent scanner tests, a retry for container-registry throttles in the
  chaos-lab idempotency test, vitest 4 test fixes, and UAT Series 246.

## [5.29.3] - 2026-11-30

This release carries two hardening fixes. It changes no score. It changes only the wording of skip reasons and scan
errors that name a target of the shapes below.

### Security

- Hardened scan outcome labels, the target names shown in skip reasons, scan errors, the dashboard and reports:
  registry user information is now redacted from one more image reference shape, and a target given without a
  scheme no longer keeps its query string or fragment.
- The trusted-targets check (`security.trusted_targets`) now reads the registry of a container image reference that
  carries registry user information the same way the container scanner does. A config that names such a reference
  with a registry outside the allowlist is now refused by the check. The container scanner already refused to scan
  such a reference, so no scan that used to run is lost.

## [5.29.2] - 2026-11-29

This release keeps TLS scans on sslyze for fresh installs, carries hardware and SNMP vendor catalog entries
re-checked against their sources, and adds one hardening fix. On an install that already had sslyze 6, it changes no
score and no finding.

### Fixed

- **TLS scans use sslyze again on a fresh install.** sslyze 7.0.0, released after 5.29.1, removed a scan command
  QU.I.R.K. requests, so with sslyze 7 every TLS scan fell back to QU.I.R.K.'s built-in TLS check without a warning,
  and results could differ from an sslyze scan. A fresh install of 5.29.0 or 5.29.1 picks up sslyze 7. 5.29.2
  requires sslyze below 7. To check an existing install, run `pip show sslyze`; if it reports 7.x, upgrade to
  5.29.2, or run `pip install "sslyze<7"`.

### Changed

- **The hardware and SNMP vendor catalogs were re-checked against their sources.** The SNMP catalog now rates
  Cisco `partial`: IOS XE 26.1 and later offers hybrid ML-KEM key exchange for IKEv2 and SSHv2 on the Cisco 8000
  Series Secure Routers, and IOS XR and NX-OS are not claimed. This SNMP rating is reference text and does not
  change scan results. The hardware catalog corrects its notes on HPE iLO, IPMI 2.0 and Thales Luna HSMs, with
  every rating unchanged, and points to NSA's live Post-Quantum Cryptography Resource Hub.

### Security

- Hardened container scan log and error text further: registry user information is now redacted from one more
  image reference shape.

## [5.29.1] - 2026-11-20

This is a fix release for installs on minimal Linux images. It changes no score and no finding.

### Fixed

- A scan no longer stops, and keeps its HTML and data reports, when the PDF browser driver cannot start. The
  scan prints a note that the PDF was skipped and exits normally.
- The install docs now list the Linux prerequisite: on Debian or Ubuntu, install `libatomic1` first, because
  Playwright's browser driver needs it and minimal and container images lack it.

## [5.29.0] - 2026-11-20

This release closes the v5.29 Truth milestone. It makes the dashboard and the report agree on far more of
what one scan found, makes History, Trends and Compare count what a scan actually observed, corrects
identity and certificate findings that were wrong or missing, hardens how connector targets are checked
against the trusted-targets allowlist, and stops a scan that mostly failed from reading as high-confidence.
`SCORING_VERSION` stays 4.0.

### Upgrade notes

**Scores move on upgrade, in both directions.** Saved reports and intelligence files keep the number they
were written with; the dashboard recomputes from stored scans, so existing scans can read differently after
you upgrade.

- **Scores that drop.** Report scores fall for endpoints that offer no TLS 1.2 or newer (TLS 1.0 and 1.1 only,
  and SSLv2 or SSLv3 only), and for endpoints that accept RC4, 3DES, NULL, EXPORT or MD5 cipher suites or SSLv2
  or SSLv3, which now raise a HIGH "Weak TLS cipher suites accepted" finding. Dashboard scores fall for ECDSA
  certificate keys under 256 bits (MEDIUM becomes HIGH), for end-of-life OpenSSL and outdated Python
  `cryptography` in container images (new findings; one replayed estate went from 42 to 27), and for
  SSLv2 or SSLv3-only endpoints (new HIGH). Dashboard scores of existing scans with weak JWT signing keys or SHA-1
  leaf certificates drop the next time you view them. A report row with an RSA key size of 0 loses a HIGH,
  and an RSA-PSS key under 2048 bits gains one.
- **Scores that rise.** New scans of mTLS endpoints gain the +6 mTLS presence credit and keep their observed
  certificate findings, and a TLS 1.2 strict-mTLS endpoint now reads as a full TLS row with an INFO "mTLS
  required" instead of "TLS handshake blocked assessment". The dashboard score rises slightly for a legacy
  protocol offered next to TLS 1.2 or newer (a small LOW), and for a TLS or HTTP row whose scan errored after
  it recorded some fields, which no longer raises dashboard HIGH or CRITICAL findings.
- **Counts that move.** History, Trends and Compare now count the findings the Findings page shows, so counts
  change for scans you already have. A measured cloud scan went from 27 HIGH to 12 HIGH and 13 MEDIUM. A full
  outage of a database, Kubernetes or cloud connector now counts up to 2N scan errors.
- **Confidence can fall.** A scan with more than 50% of its probes failing now reads a confidence of at most
  59, however many probes succeeded. Older report files keep the confidence they were written with.
- **The Slack and notify drift score** now follows the Trends page recipe, so a drift notification can differ
  from earlier ones for the same data.

### Fixed

- **Export PDF prints the scan selected in the dashboard.** Before, it always printed the most recent scan
  whichever scan was selected.
- **Dashboard and report agree on more findings.** The legacy TLS version finding, weak cipher suites,
  undersized ECDSA certificate keys, end-of-life crypto libraries in container images, the drift notification
  and the headline score no longer differ between the dashboard and the report for the covered cases.
- **notify reports scan errors and new TLS HIGH findings.** notify alerts on a new scan error and on a new TLS
  HIGH, skips a failed or interrupted scheduled run so the previous pair is not alerted again, and never
  alerts on scan errors when there is no previous scan.
- **CLI and scheduled scans write checkpoints,** and `--list-resumable` lists interrupted runs. A CLI or
  scheduled scan still in progress now reads Incomplete, not Running.
- **Identity and certificate findings are corrected.** JWT signing keys that share a key id are each evaluated; JWT or
  SAML targets that answer an unexpected document become a scan error; an uncredentialed JWT 401 or 403 reads
  missing-credentials, and a 401 or 403 from a same-origin key-set URL reads as a credentials problem; SAML metadata
  with a byte-order mark or on a `.well-known` URL reads answered.
- **The mTLS check is gentler.** It listens first and sends an HTTP request only on web-like ports or ALPN
  http/1.1, with a Host header that is safe for IPv6, ports and IDN names. The technical report shows the
  observed TLS version for an mTLS row and no longer lists it under TLS Blockers.

### Changed

- **Container images are scanned from a registry only.** A plain image reference is no longer looked up in a
  local Docker, Podman or containerd runtime first, so push a locally built image to a registry the scan host
  can reach. An image reference must be a plain registry reference, `host/repository:tag`; other forms
  are refused with a message naming the form.
- **Connector targets accept one shape.** A scalar connector target or `trusted_targets` value loads as one
  target, null or empty mean no targets, and a connector target with no readable host is refused while
  `trusted_targets` is set. The CLI exits 2 on a trust-gate refusal.
- **Compare gains Finding and Port columns,** Export PDF gains a Scan Coverage section, the Identity page
  gains a JWT key card, the dashboard shows an "mTLS required" INFO, and the per-target reason text on the
  Identity page and in Export PDF no longer shows the internal outcome code. The Executive Skipped badge shows a
  categoryless error row as Failed.
- **SNMP identification of a Palo Alto firewall no longer rates it PQC-capable.** A PAN-OS firewall that decrypts
  traffic removes post-quantum key-exchange groups, so the SNMP vendor catalog now rates PAN-OS `unsupported`
  instead of `partial`.
- **SNMP identification of a Juniper device no longer rates it PQC-unsupported.** Junos OS Evolved 25.4R1 ships
  post-quantum signatures and SSH key exchange on ACX, PTX and QFX, so the SNMP vendor catalog now rates JUNOS
  `partial`; classic Junos OS on SRX, MX and EX is not covered by that evidence.
- **SNMP identification of a Fortinet device no longer rates it PQC-unsupported.** FortiOS supports post-quantum
  preshared keys and, from 7.6.1, ML-KEM key exchange for IPsec, so the SNMP vendor catalog now rates FortiGate and
  FortiOS `partial`; TLS and management-plane PQC are not addressed.

### Security

- Hardened connector target checking: every connector target field now accepts one shape, and the trusted-targets check reads each target's host the way the connectors do. ([GHSA-6gm7-948q-7r75](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-6gm7-948q-7r75))
- Hardened the trusted-targets check, which now refuses IP literals containing non-ASCII characters. ([GHSA-6gm7-948q-7r75](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-6gm7-948q-7r75))
- Hardened the AD CS, S/MIME and code-signing LDAP connectors, which no longer follow directory referrals. ([GHSA-3jq6-mvgr-v2r2](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-3jq6-mvgr-v2r2))
- Hardened container image scans, which now pull from a registry only and accept only plain registry image references. ([GHSA-crv3-xj4c-65wq](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-crv3-xj4c-65wq))
- Hardened container scan log and error text, which now redacts registry user information from image references. ([GHSA-qh89-6q2c-56mq](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-qh89-6q2c-56mq))
- Hardened the JWT scan record, which no longer stores secret key members that a misconfigured JWKS endpoint publishes. ([GHSA-vc29-g45j-vm8g](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-vc29-g45j-vm8g))

### Known defects

- Source code scanning still records a "ruleset unavailable" scan error and reads Not assessed, because the
  upstream Semgrep `p/cryptography` ruleset is no longer available.
- Azure Key Vault key scanning has a known defect and currently records no keys.
- The Windows sensor installer script does not write a sensor identity or scan configuration, so pushes are
  rejected until the sensor is enrolled by hand; see the admin guide. A score merged from sensor reports does
  not include connector coverage skips.
- The dashboard and the report can still differ in the score they give one scan, because some findings are
  raised on one surface only. Known cases: Kerberos weak-encryption findings and DNSSEC findings (dashboard
  only); an HTTP service beside an mTLS-required TLS endpoint (HIGH on the dashboard, INFO in the report);
  TLS-designated ports configured with `scan.tls_designated_ports`, which merge and notification scores do
  not apply; and below-HIGH findings, for example the dashboard's MEDIUM finding for non-RSA certificate
  keys, which does not move the score, while the report lists more MEDIUM and LOW findings than the
  dashboard. Other findings may also differ in ways not listed here.
- The 5.28.0 known defects for the legacy TLS version finding, weak cipher suites, undersized ECDSA
  certificate keys, end-of-life crypto libraries in container images and the drift notification are
  withdrawn: those cases no longer differ between the dashboard and the report, and the headline score
  no longer differs for them either.

## [5.28.2] - 2026-11-08

This release makes the Scan Coverage section tell the truth about connectors. Before it, a connector
(JWT, S3, Vault, database, Kubernetes, GCP and others) read as having run whenever its phase merely
started, even when every one of its targets was refused or unreachable and nothing was assessed. A
connector now reads `ran` only if at least one of its targets actually answered. It changes no
scoring model: `SCORING_VERSION` stays 4.0.

**Upgrade notes:**

- **Scores can go down on upgrade.** Estates whose connectors were silently unscanned used to score
  too high, because the missing coverage cost nothing. Each connector that now reads `skipped`
  counts as one scan error and lowers the score. Measured against an answered-empty connector in a
  fixture with one TLSv1.3 endpoint, one coverage skip moved the headline score from 84 to 81 (a
  difference of 3 points); the effect is smaller the more domains a scan assesses. This applies to
  all-failed database, Vault and GCP targets and to a Vault scan with no token, which previously
  read as scanned.
- **Merged sensor scores do not see these skips yet.** A score merged from sensor reports does not
  include the new coverage skips; it is a known limitation of this release.

### Fixed

- **A connector reads `ran` only if a target answered.** Eighteen connector phases now classify by
  the outcome of each target. A phase where no target answered reads `skipped` with a named reason
  instead of `ran`. A target that answers but returns nothing (an empty bucket, a JWT endpoint with
  no tokens) still reads `ran`. Fuzzing and email keep their own handling. A source scan where every
  target fails is recorded `failed` (with a counted error row), not `skipped`, unchanged from 5.28.1,
  while the other connectors with no answering target read `skipped` with a named reason.
- **Two new skip reasons, and two reused ones.** `internal-target-refused` is recorded when server
  policy refuses every target because it is an internal address; `auth-failed` is recorded when
  every target rejected the credentials. `missing-credentials` now also covers S3, AWS, Azure and GCP
  connectors that find no usable credential when they try (Vault still checks before it starts), and
  `failed` covers a phase whose targets all errored. There are now eight skip reasons in total.
- **Partial runs show what was missed.** When some targets of a connector answer and others do not,
  the phase reads `ran` and each target that did not answer adds one scan error row, so a partial
  result is no longer indistinguishable from a complete one.
- **Failed database targets appear as rows.** A PostgreSQL or MySQL target that cannot be reached or
  authenticated now shows on the Data at Rest page as a failed row (for example "PostgreSQL
  connection failed") instead of vanishing.
- **Empty states give the recorded reason.** Dashboard pages that used to say a domain had no data
  now say why the connector was skipped, using the same reason Scan Coverage records.
- **Vault network errors are no longer reported as authentication failures.** A Vault that cannot be
  reached is now `vault-unreachable`; `vault-auth-failed` is kept for rejected credentials.
- **Credentials in target addresses are no longer shown.** Display labels strip user information
  from target addresses, including scheme-less `user:pass@host` forms.

### Added

- **New Scan warns before you submit.** When server policy would refuse an internal target, the New
  Scan page now says so before the scan starts rather than after it has recorded a skip.

## [5.28.1] - 2026-11-05

This is a fix release for 5.28.0. It closes an install trap on Python 3.15, makes a scan that
cannot run semgrep or syft say so instead of reporting a clean result, keeps the results of source
repositories that succeeded when another one fails, and makes `quirk doctor` and the release checks
tell the truth. It changes no scoring model: `SCORING_VERSION` stays 4.0.

**Upgrade notes:**

- **Python 3.15 is not supported.** 5.28.x requires Python 3.10 to 3.14. On 3.15, pip used to fall
  back silently to an old release, because the newer releases could not be installed there. The
  releases that predate the `sslyze` dependency (4.10.0 through 5.21.0) are yanked, and so are
  5.25.0 and 5.27.0, which also set no upper Python bound (yanked after the 5.28.1 tag, when the
  3.15 release smoke showed pip still selecting 5.27.0). An unpinned `pip install quirk-scanner` on
  3.15 now fails with "No matching distribution found" instead of installing one of them. Anyone who needs one of those versions can still install it with an exact
  pin, which a yank does not block: `pip install quirk-scanner==5.21.0`.
- **Scores can move down on upgrade for two kinds of scan** (see the first two items under Fixed).
  Scans with no source or container targets are not affected by the scanner-binary change.

### Fixed

- **A missing semgrep or syft no longer reads as a clean scan.** With `source_targets` set and
  semgrep not installed (or `container_targets` set and syft not installed), the domain was recorded
  as scanned with no findings. It now reads Not assessed (skipped: missing-binary), the run prints
  the install hint, and the missing tool counts as a scan error. Before rounding, such a scan
  scores about 1 to 2 points lower; the more domains a scan assesses, the smaller the effect.
  Because subscores and the headline are whole numbers, the displayed change can be larger: in a
  three-domain fixture the hygiene and modern TLS subscores each moved from 25 to 24 and the
  headline score from 84 to 81. Scans without source or container targets are unaffected.
- **Source scanning keeps the results of repositories that succeeded.** When one repository fails
  (a timeout, unreadable output, or another error), the other repositories' findings are now kept
  and each failed repository is recorded as its own scan error, with file paths redacted, instead of
  one failure discarding the scan. A failed repository appears in the dashboard's Scanner Status and
  as a "Source scan incomplete" finding. The scan still stops with an error when every repository fails; a repository path that is rejected as invalid counts as failed, not as scanned.
  Because each failed repository now counts as a scan error and the findings from the repositories
  that succeeded now count, a source scan where some repositories fail can score differently than in
  5.28.0. In the case we measured (three repositories, one succeeding with two findings, two
  failing) the headline score was 81 both ways, because both reach the same step of the scan-error
  curve; more failing repositories can add further steps. Relative to a scan with no source targets,
  one scan error costs about 3 headline points in that fixture.
- **`quirk doctor` is stricter and more specific.** It now fails (exit code 1) when run on a Python
  outside 3.10 to 3.14, warns when source or container scanning is configured with targets but
  semgrep or syft is missing, and its database check now fails for a path that cannot be used (a
  directory, a path under a file, an unwritable location, or an existing read-only database file), including a path set with
  `QUIRK_DB_PATH`. It never creates the database or its directory. A database that does not exist
  yet under a writable location is still informational on a first run.
- **The release smoke test can no longer report a pass it did not earn.** It no longer reuses a
  previous run's transcript, fails when a step is skipped, fails or never ran, refuses a port that
  is already in use, and a stalled install or scan command now fails after `Q_CMD_TIMEOUT` seconds
  (default 900) instead of hanging. README lines that change directory or set environment variables
  still run without that limit, so one that stalls can still hang the run, although it can never
  make it pass. A new check fails the run when an unpinned install on Python 3.15 selects an
  older release. The score-attribution and README link checks now fail on missing or out-of-range
  input instead of passing.
- **Source scan errors are classified by the scanner's own error code.** A "ruleset unavailable"
  error is recognised from semgrep's exit code rather than by matching words in its message.

### Changed

- **Chaos lab test environment.** The `grpc-tls` lab service was rebuilt on a current gRPC release,
  so QUIRK now measures an X25519MLKEM768 key exchange on its test endpoint. This changes the test
  lab only, not scanner behaviour.

**Known defects carried from 5.28.0 that still apply:**

- Source code scanning still records a "ruleset unavailable" scan error and reads Not assessed,
  because the upstream Semgrep `p/cryptography` ruleset is no longer available.
- Azure Key Vault key scanning has a known defect and currently records no keys.
- The dashboard and the report can still differ in the score they give one scan; see the 5.28.0
  known defects for the cases that move the score.
- The Windows sensor installer script does not write a sensor identity or scan configuration, so
  pushes are rejected until the sensor is enrolled by hand; see the admin guide.

## [5.28.0] - 2026-10-29

This release carries the **v5.28 Score & Finding Truth** milestone. It moves the readiness score
to a new model (scoring 4.0), makes the dashboard and the report agree on much more of what a scan
found, fixes four detection paths that never fired in a real scan, makes the QRAMM surfaces say
what was actually assessed, and brings the README, doctor and install guidance in line with what
the tool really does. It also lists, below, the defects we know about and have not fixed.

**Upgrade notes:** **Scores change on upgrade, and most estates score lower.** `SCORING_VERSION` is
now 4.0, and 4.0 scores are not comparable with scores from earlier versions.

- Classical certificate keys (RSA, ECDSA and EdDSA) no longer count toward readiness. All three
  are treated as quantum-vulnerable and cost the agility penalty; the old credit for ECDSA is gone.
  Only a post-quantum key exchange, or an ML-DSA, SLH-DSA or composite certificate key, earns
  agility credit, and it earns it once. A live TLS scan does not yet read an ML-DSA certificate (that
  endpoint is recorded as a scan error, not as a key), so that certificate-key credit is not
  reachable from a TLS scan today.
- Penalty counts use an absolute curve anchored at `N_REF=40`: a weakness costs points according
  to how many endpoints or certificates carry it, saturating at 40, not according to its share of
  the scan. Observing more healthy classical endpoints therefore no longer raises a score, and a
  deeper or wider scan cannot dilute a problem away. The reference calibration estates keep their
  scores, small estates score somewhat higher, and estates whose score was propped up by many
  healthy endpoints score lower.
- A post-quantum certificate-key bucket now exists (certificate key names such as Dilithium,
  Falcon, FN-DSA and SPHINCS are recognised as post-quantum), and the mutual-TLS credit is earned
  once, when the first mTLS-enforcing endpoint is seen, instead of growing with the count.
- The QRAMM overall score is the mean of the assessed dimensions only, instead of counting an
  unassessed dimension as 0, and shows how many of the four were assessed. A dimension answered
  after the score was saved, or a score saved before this upgrade, shows "Stale - recalculate"
  until Calculate Score is run again.
- The dashboard rescores past scans with 4.0; saved reports and intelligence files keep the
  version they were written with.

See [docs/report-interpretation.md](docs/report-interpretation.md) ("What scoring v4 changed") for
the model and worked examples. `quirk doctor` and `quirk qramm` also change behaviour; see below.

**Known defects in 5.28.0:**

- Source code scanning records a "ruleset unavailable" scan error and reads Not assessed, because
  the upstream Semgrep `p/cryptography` ruleset this scanner used is no longer available. The error
  is counted, so a scan that sets `source_targets` scores lower than it did before.
  With semgrep not installed, a scan that set `source_targets` was instead recorded as ran with no
  findings; fixed in 5.28.1.
- Azure Key Vault key scanning has a known defect and currently records no keys.
- The dashboard and the report can still differ in the score they give one scan, because they
  derive findings separately. Known cases that move the score: the legacy TLS version finding
  (the dashboard rates the negotiated version HIGH, the report rates the offered versions LOW);
  weak cipher suites (HIGH on the dashboard with no report counterpart); undersized ECDSA
  certificate keys (HIGH in the report, MEDIUM on the dashboard); end-of-life crypto libraries in
  container images (only the report lists them, so only the report's ceiling sees them);
  Kerberos weak-encryption and DNSSEC findings, and some other report-only high or critical
  findings;
  TLS-designated ports configured with `scan.tls_designated_ports`, which merge and notification
  scores do not apply; and the drift notification's score, which can disagree with the Trends page.
  Other findings may also differ in ways not listed here.
- The Windows sensor installer script written for this release does not write a sensor identity or
  scan configuration, so pushes are rejected until the sensor is enrolled by hand; see the admin
  guide.

### Added

- **`quirk doctor` tells required from optional.** A missing optional external tool (nmap, syft,
  semgrep) is shown as informational and no longer fails the check, and a database that does not
  exist yet on a first run is informational rather than a failure.
- **Python 3.10 to 3.14 are supported** (3.15 is not yet supported). The README now states the
  range and the `playwright install chromium` step that PDF reports need.
- **QRAMM self-assessed scores.** Answered SGRM, DPE and ITR practice areas, which used to show no
  score, now show their scores with a "Self-assessed" marker on the dashboard and in the PDF; the
  PDF counts Scanner-measured, Self-assessed and Not assessed practice areas.

### Changed

- **The readiness score follows scoring 4.0** (see the upgrade notes). The "Plan ECDSA adoption"
  roadmap item is now "Plan post-quantum (PQC/hybrid) certificate adoption", and "Increase scan
  coverage" appears whenever a scan has scan errors, with a projected score lift.
- **Dashboard and report agree on more.** Certificate-expiry findings (now MEDIUM within 30 days)
  and refused or timed-out mail ports feed both scores: those ports are no longer counted as
  plaintext, and Data in Motion is unassessed when no mail server answered. Trend, timeline,
  multi-sensor merge, per-segment and Compare scores, the printed band of `quirk sensor merge`
  and the Slack drift band now apply the CRITICAL and HIGH consequence ceilings, and derive their
  findings as the headline does. API-level tests pin this on covered fixtures. Merge-run scores
  stored before this release are not recomputed.
- **Finding state follows what scans observed.** Detected findings are open and read as
  exploitable in VEX; a finding a later scan rechecks and finds fixed is closed and reads as
  RESOLVED. Fast-mode TLS findings still cannot close, and scans recorded earlier still read Not
  Verified. Burndown counts follow the same state.
- **Report cover and header brand.** The HTML and PDF report header shows the brand wordmark, and
  the cover title and borders use the Ink-violet brand accent.
- **`quirk doctor`, `quirk qramm` and `quirk cve`** print their own help at every level without
  running anything, and reject an unknown action or extra argument with exit status 2.
  `quirk cve status --format=json` now emits JSON. Scripts that passed extra arguments to
  `quirk doctor` must drop them.
- **README links** resolve when followed from the PyPI project page.

### Fixed

- **Drift notifications fire again**, because the notifier now compares the two most recent scan
  runs instead of a scan with itself; the trend timeline shows one point per scan run.
  `quirk sensor merge` keeps every endpoint of each sensor's latest push.
- **Detection paths that never fired now do.** `--inventory-code-signing` finds the code-signing
  certificates the TLS scan sees. Kerberos etype enumeration works against KDCs that require
  pre-authentication: the probe names a configurable principal
  (`connectors.kerberos_probe_principal`, default `Administrator`), and a KDC that does not know
  it produces an explicit "etypes unavailable" row. Kerberos targets must be listed by FQDN.
  `--auth-*` credentials reach the JWKS endpoint, and an unsigned bearer token (`alg:none` or no
  `alg`) now produces a CRITICAL finding. `--auth-basic` takes `user:password`; a pre-encoded or
  colon-less value is rejected, so operators who passed `base64(user:password)` must switch.
- **QRAMM surfaces tell the truth.** A dimension with no answered question reads "Not assessed"
  instead of level 1 or 0.0; the Compliance Map tab refreshes after Calculate Score; the
  print/PDF QRAMM page loads for a scored session instead of timing out. An overall mean below 1.0
  reads "Below Basic".
- **A Kerberos result that recorded no encryption types**, or only a scan error, no longer counts
  the identity domain as assessed.
- **The bundled JetBrains Mono font is served** by `quirk serve`, so the dashboard renders in it.
- **Install hints paste safely into zsh**: every printed `quirk-scanner[extra]` hint is quoted.
- **The README no longer promises what the tool does not do**: claims about source scanning,
  Key Vault coverage and the Windows installer were narrowed or removed.

## [5.27.0] - 2026-10-15

This is the first release since 5.25.0. It carries the untagged **v5.26 Accessibility & Instrument
Truth** and **v5.27 Launch Readiness** milestones: the contrast and keyboard accessibility drain,
the score gauge fix, the brand identity and dashboard re-theme, a claim-by-claim review of every
user-facing doc, and a round of pre-release security hardening.

**Upgrade notes:** `quirk serve` now exits with an error when its config file exists but cannot be
read, and protected API routes answer 503 in that state. This includes a config file that goes
missing or empty after a running `quirk serve` or `quirk scheduler` has read it with settings in
it: it is treated as unreadable until the file is restored or the process is restarted.
`quirk sensor enroll` and `quirk sensor push` require an `https://` console URL for non-loopback
hosts unless `--allow-insecure-console` is given, so re-enroll existing sensors that use an
`http://` console. **No score-model changes: `SCORING_VERSION` stays 3.0.**

### Added

- **Keyboard access to scrollable dashboard tables (KBD-01).** A table too wide or too tall for
  its space becomes a single Tab stop that the keyboard can scroll, shows a focus ring on keyboard
  focus, and is announced to screen readers as a named region. A table that fits its space adds no
  Tab stop.
- **QU.I.R.K. brand identity.** The brand logo appears in the README (light and dark variants),
  in the "Generated by" colophon of HTML, PDF, DOCX and dashboard-exported (`/print`) reports
  (falling back to the text name if the logo cannot be embedded), as the dashboard favicon, and in
  the sidebar. PDF reports now print the report footer, which the print stylesheet used to hide.
- **`--allow-insecure-console` for `quirk sensor enroll`**, for the rare case of enrolling a
  sensor against a non-loopback console without TLS.
- **PyPI project links.** The package now declares `[project.urls]`, so the PyPI page links to the
  repository, documentation and issue tracker.

### Changed

- **The dashboard accent is Ink-violet.** The primary and accent colour moved from teal to
  Ink-violet (`#af89f5` in the dark theme, `#6933cc` in the light theme), as part of the dashboard
  re-theme.
- **WCAG AA contrast across the dashboard.** The v5.26 contrast drain and design calls restored AA
  contrast on the CBOM Safe badge and across the remaining flagged pairs. The orange HIGH badges
  on Compare, Scan History, Hardware and Motion, and the green badges on Certificates and Hardware,
  now use dark text instead of white. The badge colours themselves are unchanged.
- **`security.trusted_targets` covers every host a scan contacts**, including `include_ips`,
  connector host fields, dashboard jobs, schedules and scheduled runs.
- **Sensor push audit rows record the source address and sensor id**, and rate-limited pushes are
  audited. Error and log text for URL fetches, credential references and LDAP DNs is tightened,
  and `quirk token` wording is clearer.
- **The Effective Config preview** now shows the server's `allow_internal_targets` setting and
  which credentials the form has filled.
- **The chaos lab's `storage-s3` profile runs moto instead of MinIO.** The `minio` and
  `minio-seed` services now use the `motoserver/moto:5.2.3` image, because the pinned MinIO
  images can no longer be pulled.
- **README images are pinned to the release tag**, so they keep rendering after the default
  branch moves.

### Fixed

- **Score gauge arcs drew mirrored.** A 20/100 score rendered about 90% full. The gauges now draw
  the arc that matches the score.
- **Install hints and the `quirk init` template named the wrong PyPI project.** They now name
  `quirk-scanner`.
- **QRAMM Calculate Score and the QRAMM compliance map no longer fail with HTTP 403.** Both
  dashboard calls now go through the dashboard's API client, which sends the CSRF request header.
- **The JWKS verify-disabled advisory is reported as a HIGH finding** that does not change the
  readiness score.

### Security

- Hardened the cloud-metadata address block in outbound URL validation, which now also applies to IPv4 addresses carried in IPv6 forms. ([GHSA-76c3-3ffh-h7f5](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-76c3-3ffh-h7f5))
- Hardened OpenAPI spec URL fetching: each redirect hop is re-validated against the scope and URL checks, and the REST fuzzer and the RabbitMQ management probe do not follow redirects. ([GHSA-fjhj-g6jr-64vf](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-fjhj-g6jr-64vf))
- Hardened OpenAPI spec fetch error text, which is now allow-listed. ([GHSA-34m5-7cjv-2c7w](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-34m5-7cjv-2c7w))
- Hardened credential-reference error text, which now names only the scheme and kind. ([GHSA-m9xr-qvjm-7rwg](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-m9xr-qvjm-7rwg))
- Hardened dashboard operator-auth configuration loading, so a config that cannot be read no longer leaves the dashboard unprotected. ([GHSA-73cp-88p4-cqfw](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-73cp-88p4-cqfw))
- Hardened the sensor enrollment console URL scheme policy: non-loopback consoles require `https://` unless `--allow-insecure-console` is given. ([GHSA-h98h-cpwc-2fr9](https://github.com/0xD1g5/QU.I.R.K/security/advisories/GHSA-h98h-cpwc-2fr9))

### Documentation

- **Every user-facing doc was reviewed claim by claim against the code**, with the install,
  command and version claims corrected and the master guide regenerated.
- **The README hero image was retaken** and the README refreshed for public launch with an
  accurate scan list and working install commands.

Internal: branch-CI-aware phase verification, the accessibility ratchet and browser harness, and
vitest flake fixes keep the release gates honest.

## [5.25.0] - 2026-09-28

This release carries **four** development-complete milestones as a single publish, not three —
no tag was cut after `v5.21.0` (2026-09-10), so v5.22, v5.23, v5.24 and v5.25 are all unreleased
together. **v5.22 Release & Parity Tail** published `v5.21.0` to PyPI and closed out connector
and scan-behavior dashboard parity. **v5.23 Deliverable Experience** shipped consulting-grade
reporting CLI/config-side, a score-lift roadmap re-frame, and a finding storyline drawer.
**v5.24 UAT Coverage Drain** made the UAT gap worklist self-deriving, added a real browser E2E
tier, made v5.23's report artifacts dashboard-reachable, and hand-re-verified catalog freshness.
**v5.25 Score Truth & Release Cut** closed the score-parity gap between the report and dashboard
pipelines, corrected denominator semantics, recorded a measured decision to ship no P2b fix, and
fixed two shipped product defects. Several items below are qualified rather than unconditional —
the qualification is kept in the bullet, not smoothed away.

**Breaking change in meaning, not mechanism:** readiness scoring moved to v3 in this release (see
Changed, below) and denominator semantics were corrected in v5.25 — together these mean **every
score this product has ever emitted moves, substantially and downward, and is not comparable to a
score computed after this release.** Re-scan or re-score before comparing.

### Added

- **v5.22 Release & Parity Tail** — 999.104 fully closed: Tier 2 (37 residual connector detail
  fields dashboard-settable) and Tier 3 (19 scan-behavior fields — 11 timeouts, 2 backoff, 5
  concurrency knobs, `tls_designated_ports`), via the lockstep-widened connectors overlay and
  `AdvancedScanFields` (`.planning/MILESTONES.md:150-152`).
- **v5.23 Deliverable Experience** — consulting-grade reporting shipped CLI/config-side
  (RPT-01..05): report branding and templates. The dashboard exclusion was deliberate (RPT-03
  guards it as a path-traversal surface), not an oversight — v5.24 later made those artifacts
  dashboard-reachable. Also shipped: a score-lift roadmap re-frame (LIFT-01..05) surfacing
  projected-score deltas, and a per-finding storyline drawer (STORY-01/02)
  (`.planning/MILESTONES.md:95-102`).
- **v5.24 UAT Coverage Drain** — the UAT gap worklist now derives itself (COV-01/02/03):
  `docs/uat-coverage-gaps.md` is generated and gated, regenerating byte-identically; open GAPs
  went 47 → 43 → 41. A real Playwright browser tier exists where jsdom structurally could not
  reach (COV-05, COV-10), and the consulting-grade report artifacts from v5.23 became reachable
  through an auth-gated, containment-guarded dashboard route (DELIV-01/02)
  (`.planning/MILESTONES.md:19-34`).

### Changed

- **Readiness scoring is now v3: consequence is absolute rather than proportional, and a
  quantum-blind estate can no longer score 100** (999.115). **`SCORING_VERSION` is bumped `2.0` →
  `3.0`, and every score this product has ever emitted moves — substantially, and downward.** This
  is a change to what the number *means*, not a recalibration of it. Under v2 every penalty was
  `prevalence × weight`, so a serious problem was diluted by everything around it that happened to
  be fine: five open CRITICAL findings counted for less in a large estate than in a small one, and
  the product's strongest possible statement about a catastrophic 31-host estate was the incoherent
  "87 — FAIR", the digits saying one thing and the label another. Six changes land together:
  - An **absolute consequence ceiling** keyed to the *count* of open CRITICAL/HIGH findings, applied
    to the score before the band is derived so the number and the label can never disagree again.
    Its thresholds are derived from the published band table rather than chosen. The ceiling
    **compresses** the score into the permitted range rather than clamping it flat — a capped estate
    still gains points for remediation, and still responds to the strict/balanced/lenient profiles.
  - **"No PQC, no 100"** — an estate with no observed hybrid post-quantum key exchange is capped at
    the top of GOOD. Implemented as a ceiling rather than a bonus because the existing +8.0 PQC
    bonus was being absorbed entirely by the per-domain 25-point clamp and moved the score by
    exactly zero.
  - A **non-linear prevalence curve**, so a small-but-real prevalence is no longer treated as
    proportionally trivial.
  - **Undetermined certificate key types no longer score as best-case**, so the model stops
    rewarding not looking.
  - **`agility_high_impact_ratio` removed** rather than re-denominated — a finding count is not a
    population that badness is proportional to, and consequence now reaches the number directly.
  - **Report drivers can no longer cite a domain the headline excluded as unassessed.**

  Phase 184.4's decision that severity caps the *band* but never the *number* is **superseded**; its
  rationale is preserved in full at
  `.planning/decisions/999.115-severity-caps-the-number-supersedes-184.4-D-03.md`. Its
  comparability argument is discharged by the version marker rather than abandoned — every report
  surface discloses that v3 and v2 scores are not comparable, and QU.I.R.K. does not back-migrate
  stored rows. **Whenever a ceiling binds, the score carries a reason naming the finding set that
  capped it and the uncapped figure** (e.g. *"5 open CRITICAL findings — score limited to 18
  (computed 81)"*), so a capped number is never delivered as a computed one. Measured against
  operator-set calibration bands, supplied blind: a pristine PQC-ready estate 100 (EXCELLENT), a
  well-run estate with no PQC 78 (GOOD), a typical enterprise 46 (FAIR), a neglected estate 24
  (POOR), and the 31-host purpose-built vulnerable estate 87 → **18**. If you hold a previously
  delivered score, re-scan or re-score the evidence before comparing it to anything produced after
  this release.
- **v5.25 — cross-surface score parity (Phase 210) and denominator correctness (Phase 211).**
  One scan now yields the same headline score, CRITICAL count and certificate count from the
  report pipeline and the dashboard pipeline. Phase 210 closed the CRITICAL-count and
  certificate-count divergence but left the headline score itself 1 point apart (Success
  Criterion 5 **NOT MET** by Phase 210's own work). **Criterion 5 was subsequently satisfied by
  Phase 211's denominator-correctness fix, not by Phase 210's** — live measurement:
  report 18/100 == dashboard 18/100, all six subscores matching, root-caused to a finding-title
  vocabulary mismatch plus a LOW-severity-proxy structural zero. Every ratio penalty divides by
  the population its numerator is drawn from (DENOM-01/02/03; this work had already landed via
  `0b0ed1c7` before Phase 211 re-scoped to verify + investigate). One residual is disclosed and
  explicitly not tag-blocking: DENOM-03's width-neutrality clause measured **inverted**
  (narrow 2-port scan 20/100 vs. wide 14-port scan 18/100 on the same estate)
  (`.planning/ROADMAP.md:24-40`).
- **v5.25 — score dilution, decision only (Phase 212).** A written, measured denominator
  decision for the P2b scan-scope-dilution defect exists; **no implementation ships in this
  release.** VERDICT: **RECOMMEND NONE** — no candidate cleared both measurement axes (scan-scope
  normalisation showed zero mitigation; the distinct-hosts candidate was unfalsifiable by
  construction and broke ladder monotonicity; the absolute-exposure candidate was structurally
  uninformative on one axis). The P2b defect remains **deferred, not fixed**
  (`test_p2b_...` stays `xfail(strict=True)` by design); its implementation is explicitly owned
  by a post-v5.25, operator-reserved phase — **not** Phase 214
  (`.planning/ROADMAP.md:44-55`, `.planning/decisions/212-score-dilution-denominator-decision.md`).

### Fixed

- **`sslyze` is now a declared dependency — it drives the primary TLS scanner and every
  email/broker TLS probe, but was declared nowhere in `pyproject.toml`.** Not in core
  `dependencies`, and not in any extras group (`email` was an empty list; `broker` held only
  `redis`), so a clean `pip install quirk-scanner` — with or without extras — never installed it.
  Nothing failed loudly because every consumer guards the import: the TLS scanner degraded
  silently to its stdlib `ssl`+`cryptography` fallback, shipping the flagship scanner in reduced
  mode with no error, while the email and broker connectors were refused outright by the
  dashboard availability gate ("Scan rejected: Email / SMTP is not available in this
  environment"). Across an 82-package dry-run resolution, `quirk-scanner` is the only package
  that requires `sslyze` — there was no transitive path, so it worked in practice only where
  sslyze happened to already be present. Declared in **core** (floor `>=6.2.0`, matching the
  `__version__`-shape normalization already in `_scan_one_sslyze`); binary dep `nassl` ships
  wheels for cp310-cp314 across macOS arm64, manylinux, musllinux and win_amd64, so no supported
  platform needs a toolchain. Operators with an existing install must re-run `pip install` —
  updating source alone will not install it, since `pyproject.toml` is install-time metadata the
  running code never consults. **Note the transitive constraint:** sslyze pins
  `cryptography<47`, so the effective core window is now `44.0 <= cryptography < 47`. A clean
  install is unaffected even with `[identity]` — pip resolves cryptography 46.0.7 alongside
  pyOpenSSL 26.2.0, which accepts it. An *incremental* `pip install sslyze` into an environment
  already holding pyOpenSSL >= 26.4 (which requires `cryptography>=49`) will downgrade
  cryptography and leave pyOpenSSL unsatisfied, because pip's resolver does not reconsider
  already-installed distributions; re-run the full install command to re-resolve, then
  `pip check`. QUIRK imports pyOpenSSL nowhere, so only impacket-backed Kerberos/AD scanning is
  affected while the environment is inconsistent.
- **Optional-dependency install hints no longer name a command that cannot fix the failure.**
  `email_scanner.py` and `broker_scanner.py` told operators to run `pip install 'quirk[motion]'`
  for a missing `sslyze` — the wrong package name (`quirk-scanner`) and an extras group that
  never contained sslyze. A contract test asserted the literal `"pip install 'quirk["`, pinning
  the false hint in place; it now asserts the message *shape* rather than the payload.
  `docs/operators-guide.md`'s extras table was regenerated from `pyproject.toml`, which revealed
  all four of its rows had drifted (`[identity]` listed two core dependencies as extras;
  `[cloud]` named a package it does not contain).

- **Readiness-score ratio denominators now divide by the population their numerator is drawn
  from, not by the scan's probe count** (999.113). **Every readiness score this product has ever
  emitted was computed under the old semantics and will not match a re-score under the new one —
  this is not a rounding tweak, it is a change to what the number means.** Previously, 34 of the
  35 ratio penalties that make up the readiness score divided by `totals.endpoints` — the count
  of hosts x probed ports, including ports where nothing was found — rather than by the actual
  population the numerator counts (certificates, assessable endpoints, or non-informational
  findings). The practical effect: widening a scan's port list, or adding more badly-configured
  hosts to an already-scanned estate, diluted every real weakness proportionally and could make
  the score go UP even though nothing about the infrastructure improved. Measured example: a
  31-host estate with 5 CRITICAL / 14 HIGH / 33 MEDIUM findings and 29% of its certificates
  expired scored 91/100 with the Identity subscore at a perfect 25/25 under the old semantics.
  Certificate-family ratios (expired/expiring/self-signed certificates) now divide by the number
  of certificates actually observed; endpoint-family ratios (plaintext HTTP, HTTP-on-TLS, legacy
  TLS, unknown services, mTLS) now divide by the assessable (non-advisory, non-unreachable)
  endpoint count; the high-impact-findings ratio now divides by actionable (non-informational)
  findings instead of all findings. If you have a stored or previously-delivered score from before
  this release, it is not directly comparable to a score computed after it — re-scan or re-score
  the underlying evidence if you need an up-to-date number. See
  `.planning/decisions/999.113-denominator-semantics.md` for the full rationale; domain/connector
  ratios (database, storage, Kubernetes, Vault, email, broker, Kerberos, SAML, DNSSEC, S/MIME,
  AD CS) move to a strict improvement over the old denominator but are not yet population-correct
  — tracked as a follow-up.
- **v5.22 — the standing backlog-reconciliation gate (GATE-04) is green end-to-end.** The
  long-standing local-only red was fixed by escaping fake worked-example IDs (U+2011, 9 files);
  the full-suite expected failing-node SET reached empty for the first time in project history
  (`.planning/MILESTONES.md:153-154`).
- **v5.24 — catalog freshness was re-verified by hand (STALE-01/02), and the finding was not
  what anyone expected.** Not that source URLs had rotted, but that 5 of 5 claims checked were
  WRONG, in both directions — most sharply Palo Alto, whose entry was **inverted**: it claimed
  PAN-OS supports X25519MLKEM768 for TLS decryption, when the NGFW actually strips PQC groups
  from ClientHello, making it a downgrade point rather than a capable device
  (`.planning/MILESTONES.md:35-38`).
- **v5.24 — COV-04 closes at 27 of 28, not 28 of 28.** Success Criterion 1 is recorded **NOT MET
  AS WRITTEN** and its checkbox left unchecked on purpose, so the shortfall stays visible rather
  than rounding to a pass. The sole remainder, `UAT-7-12`, was at the time an accepted
  product-absence FAIL — `certificates.tsx` had no sort state, no column handler and no table
  library — and is the same case Phase 213 (below) went on to fix for real
  (`.planning/MILESTONES.md:50-53`).
- **v5.25 — two shipped product defects fixed for real (Phase 213, UAT Series 7).**
  `UAT-7-12` now **PASSes**: certificate-table sort uses a real `Date` sort
  (`sortingFn: "datetime"`), not a display-string sort. `UAT-7-21` (hardcoded colour literals
  bypassing theme tokens) is a **QUALIFIED PASS** — the detector had been under-reporting by
  roughly half; widening it found 205 literals across 17 files, not the 95 originally seen, and
  the pass rests on the widened gate's red-then-green transition plus operator visual
  confirmation, never the source gate alone. Two Pass Criteria bullets (electric-blue accent,
  dark-background consistency) remain **uncovered by any instrument** and are named as such, not
  silently absorbed into the pass (`.planning/ROADMAP.md:58-68`).
- **v5.25 — REL-04 (public release-body backfill) confirmed already satisfied, no action taken.**
  All 7 named releases (`v5.7.0`, `v5.8.0`, `v5.12.0`, `v5.15.0`, `v5.18.0`, `v5.19.0`,
  `v5.21.0`) already carry their real `## [x.y.z]` CHANGELOG section as their public GitHub
  release body, confirmed by two independent instruments (`gh release view --json body` and the
  GitHub releases API). 8 older, genuinely boilerplate-only releases (`v5.5.1`-`v5.6.0`) were
  found and filed as a separate backlog item rather than actioned here — they require authoring
  notes from scratch, not extraction (`214-CONTEXT.md:30-44`, F1/F2).

### Known Limitations

- **v5.23 — INT-01 (Phase 201→202 seam), accepted OPEN, not fixed.** `scan_run_id` resolution
  diverges between the roadmap's `score_lift` computation and the finding storyline drawer for
  any scan whose endpoints do not all share one `scan_run_id` — a real, shipped topology
  (distributed console/sensor). The roadmap can show a real `score_lift` while the drawer shows
  `None` for the same finding (`.planning/MILESTONES.md:105-113`).
- **v5.25 — the P2b score-dilution defect is deferred, not fixed** (see Changed, Phase 212,
  above); its implementation is owned by a post-v5.25, operator-reserved phase.
- **v5.25 — REL-03 (the actual PyPI publish) is MET, not pending. CORRECTED 2026-09-28,
  post-publish.** The claim this bullet carried until now was written before the tag existed and was
  falsified by the very push that composed and published this release body. It is preserved verbatim
  rather than deleted, per this project's correct-in-place convention:

  > *"v5.25 — REL-03 (the actual PyPI publish) is PENDING, operator-reserved. This release's
  > `workflow_dispatch` dry run is the strongest evidence obtainable without a tag; it is **not**
  > the same as a real publish, and this CHANGELOG entry does not claim it is."*

  What actually happened: the operator created and pushed the annotated `v5.25.0` tag (tag object
  `0d948b46`, dereferencing to `de74b118`), firing `release.yml` as **run `36497076444`**
  (`event=push`). The `Publish to PyPI (Trusted Publishers + Sigstore)` job read **`skipped`** on the
  dry run (`36490856185`) and reads **`success`** on this one — the exact transition the release
  criterion demanded — alongside `Attach zip to GitHub Release` = `success` and
  `Compose release notes from CHANGELOG` = `success`. PyPI, queried directly rather than through
  GitHub Actions, serves `quirk-scanner` **5.25.0** (`quirk_scanner-5.25.0-py3-none-any.whl` +
  `quirk_scanner-5.25.0.tar.gz`). The body that run composed and published was byte-identical
  (17,794 bytes) to the composer's archived dry-run output — so `release.yml:436`'s `body_path` half
  is exercised for the first time. The body now on the release page is that one with **this bullet**
  corrected and nothing else changed, archived as `214-release-notes-published.md`; the diff between
  the two was inspected and contains only this bullet. Scoped precisely: this is the first
  **`push`**-event run of `release.yml` since the CHANGELOG composer landed (`7b9eb4cc`,
  2026-09-13 17:16 -0400); the previous push run, `v5.21.0`
  (2026-09-10 10:14 -0400), predates it by three days and shipped the static hardcoded body that
  *was* the `999.109` defect. Command-by-command evidence:
  `214-PUBLISH-EVIDENCE.md`. `214-NOT-MET-AS-WRITTEN.md` § A is **DISCHARGED**; its § B
  (criterion 1's deliberate four-milestones-not-three deviation) **stands**.

## [5.21.0] - 2026-09-10

Two development-complete milestones, shipped as a single release: v5.20's readiness-score
correctness fixes and v5.21's dashboard parity and quantum-exposure capability work.

### Added

- **Connectors panel** (PARITY-02, PARITY-03, Phase 193) — the scan-creation form gained a
  Connectors panel exposing all 25 `enable_*` connectors (Identity, Cloud, Database, Email &
  Broker, OT/ICS, Source & API), each showing live availability with a disabled reason and
  install hint when a connector's dependency is missing, masked (never-persisted) credential
  inputs for enabled connectors, and a submit-time 422 gate that rejects a job before it is
  created if a resolved connector is unavailable — whether explicitly toggled or auto-enabled by
  a profile preset.
- **Advanced scan-fields panel** (PARITY-04, Phase 194) — a collapsible Advanced section on the
  scan form exposing TLS ports, TLS enumeration mode (Fast/Deep), discovery options, per-protocol
  timeouts and retry count, and data classification, feeding the same live effective-config
  preview the Connectors panel uses so the operator can see exactly what will be scanned before
  submitting.
- **Executive Verdict layer** (VERDICT-01, Phase 194) — the dashboard's executive page now shows
  an always-on verdict band (safe / at-risk / vulnerable) driven exclusively by the scan's
  server-computed rating, never re-derived from the raw score client-side, with an honest
  "Verdict not available for this scan (pre-v5.21 data)" state for scans that predate this
  feature and an inline note when a score has been capped.
- **Quantum Exposure Map dashboard tab** (MAP-01, MAP-02, MAP-03, Phase 195) — a new dashboard
  tab visualizing key-reuse relationships between scanned endpoints as a graph, built entirely
  from real, already-collected scan evidence with zero fabricated or inferred edges and a
  score-firewall guard proving the map can never influence the readiness score. Operator-declared
  crown-jewel reachability scoring was investigated and deliberately deferred (parked as backlog
  item 999.107) after confirming no scanned environment currently produces the live data that
  feature would need.
- **Scan Coverage and Effective-Config visibility** (OBS-01, OBS-02, PARITY-01, Phase 192) — scan
  jobs now surface a Scan Coverage summary (what was actually scanned vs. what was configured)
  and an Effective-Config panel with a live preview, including a Raw YAML tab, showing exactly
  what configuration a scan will run with before it starts, with credential values fail-closed
  redacted on every surface.

### Fixed

- **Phantom-certificate disclosure** (DASH-09, Phase 194) — TLS endpoints that failed the
  handshake (no subject, scan error) are no longer silently dropped from the certificate list on
  both the dashboard and the print/PDF report; both surfaces now disclose "{N} TLS endpoints
  failed handshake and are not shown" whenever endpoints are excluded, so an all-phantom scan
  reads as a real, disclosed finding instead of a suppressed empty list.

### Changed

- **Scoring v2 — not comparable with pre-5.20 scores** (SCORE-06, SCORE-07, Phase 188). This is
  the migration/communication decision record for the readiness-score integrity fixes shipped in
  Phase 188 — write it here, not only in planning files, because a formula change that moves every
  historical score is a silent drive-by unless a client can read what changed.

  - **Exclude-and-rescale.** `compute_readiness_score()` no longer credits a domain it never
    assessed with a fabricated full 25/25. The headline score now rescales over only the domains
    with assessable evidence: `sum(assessed subscores) / (domains_assessed * 25) * 100`, replacing
    the old fixed `÷ 1.5` rollup. Every report surface (CLI markdown, HTML, DOCX, the dashboard
    executive page, and `intelligence-{stamp}.json`) now discloses `"N of 6 domains assessed"`
    alongside the score.
  - **Scores are NOT comparable with pre-5.20 scores.** A scan that shows a lower number after
    upgrading may simply be reporting honestly on fewer fabricated points, not a regression in
    posture. Compare trend lines only within the same `scoring_version`.
  - **Historical database rows are deliberately NOT back-migrated.** Rows written before this
    change keep the old fixed-divisor arithmetic baked into their stored score; QU.I.R.K. does not
    rewrite history to make old and new scores artificially comparable.
  - **Every score-bearing output now carries a scoring-version marker.** New reports and API
    responses carry the following note verbatim:

    > scoring v2 — not comparable with pre-5.20 scores

  - **A zero-assessed scan reports "not computed", never a fabricated 0 or 100.** If no domain has
    assessable evidence, the score is `None`/absent rather than a misleading number.
  - **Severity-band thresholds now have a single producer** (SCORE-07). `quirk/severity_bands.py`
    is the one source of truth for the EXCELLENT/GOOD/MODERATE/FAIR/POOR boundaries; the dashboard
    gauge, the notify payload's severity mapping, and the report band all read the same thresholds.
    The dashboard gauge's color boundaries shifted as a direct consequence (green now begins at 70,
    not 80; amber covers 35-69, not roughly 50-79; red begins below 35, not below 50) — this is the
    gauge now agreeing with the report band, not a new inconsistency.

Separately from the product changes above: the GSD release toolchain that authors this project's
own planning files had a second, semantic defect class (`phase.complete`/`milestone.complete`
reporting a phase closed without checking that phase's own plans actually finished) found and
filed open during this window, alongside continued hand-written closes under the pre-image +
signature-diff protocol. This is operator-machine-local tooling work, not a change to the shipped
product.

## [5.19.0] - 2026-09-07

Ten phases (182 through 186.1), one milestone: readiness-score correctness, drift-proof
test-suite honesty gates, an a11y baseline stabilization, and two carried-forward defects
drained — shipped as a single release.

Separately from the product changes below: the GSD release toolchain that authors this project's
own planning files had its state-corruption defect class (TOOL-01 through TOOL-05) closed on this
machine — 21 sites across 4 files in 2 separate installs were scoped after a run-time source scan
found 29 affected sites where planning had predicted 6, proven by a live re-demonstration against
the real, tracked `.planning/STATE.md` restored byte-identical. This is an operator-machine-local
tooling fix, not a change to the shipped product; a second, semantic defect class in the same
toolchain was found and filed open rather than folded into this closure.

### Added

- **Readiness-score correctness** (SCORE-01..SCORE-05) — coverage-metric calculation corrected,
  default out-of-the-box config now actually scans what it claims to, scan timestamps corrected,
  and a single-producer severity-band contract (`quirk/severity_bands.py`) collapses previously
  duplicated band logic into one source of truth.
- **Drift-proof test-suite honesty gates** (DRIFT-01, DRIFT-02) — the fork-safety gate now derives
  its covered file set from a live glob instead of a hand-maintained list, and the skip registry
  keys entries by `(file, qualname)` with alias-aware AST resolution so an entry survives line
  shifts and previously-invisible skip sites are now caught.

### Fixed

- **Carried-forward defect drain** (TRIAGE-01, TRIAGE-02) — a stale Keycloak certificate fixture
  and a plaintext-HTTP classifier gap, both carried forward from prior milestones' chaos-lab and
  findings-model work, are cleared.

### Changed

- **Accessibility baseline environment stabilized** (DRIFT-03) — the a11y test environment now
  produces a reliable, hand-verified baseline for future violation tracking.

## [5.18.0] - 2026-09-02

The first release since 5.15.0 (2026-08-26). Two milestones of user-visible fixes — v5.16 Review
Drain & Gate Integrity (Phases 164-171) and v5.17 Defect Drain (Phases 172-176) — were developed,
merged, and archived but never tagged; both ship here as one release rather than being
retro-published separately, since their content was never a separable source-tree state. This
release also includes Phase 177's own release-toolchain repair.

### Added

- **UAT corpus integrity, permanently enforced** (v5.16, UATREC-03/UATREC-04) — a standing gate
  (`tests/test_uat_zero_undispositioned_gate.py`) keeps all 666 UAT case headings dispositioned
  going forward; the corpus itself went from 377 undispositioned cases to zero.
- **First-run correctness** (v5.16, FIRSTRUN-01/02/03) — the command the dashboard's empty state
  instructs a new user to run now exists and works; a mistyped `--targets` argument fails with a
  coded error (`TARGET-001`/`TARGET-002`) instead of an uncaught `FileNotFoundError` traceback.
- **Coded fuzzing safety** (v5.17, SAFE-01/SAFE-02) — `--fuzz` hard-aborts before issuing any
  request when stdin is non-interactive, printing a coded error and exiting non-zero; `--fuzz-budget`
  is enforced at its documented 500-request ceiling rather than only the 50 default.

### Fixed

- **Three screen-reader-blocking accessibility violations** (v5.16, A11Y-02) — icon-only radix
  dropdown triggers now carry discernible labels; all 291 previously-baselined axe violations
  carry a recorded impact level and WCAG reference instead of accumulating silently (A11Y-01).
- **A CRITICAL evidence-injection vulnerability** (v5.16, CR-01, found during Phase 169 code
  review) — a newline-splicing defect in `scripts/uat_disposition_apply.py`'s evidence-field
  validation could fabricate a fully-`[x] PASS` UAT case past all three anti-fabrication guards at
  once. Fixed in two layers, with 8 regression tests proven to fail against the pre-fix code.
- **A macOS `fork()`-after-`Network.framework` SIGSEGV** affecting subprocess-spawning CLI tests
  under full-suite load (v5.16, GATE-03) — every CLI-runner test file now goes through a shared
  `run_fork_safe()` helper, forward-locked by an AST-based gate requiring `close_fds=False`.
- **Raw target URL disclosure in spec-parsing errors** (v5.17, SAFE-03) — `SpecParsingError` and
  its sibling error paths now report a redacted URL preview, never the full raw target.
- **Dashboard score disagreed with the CLI score under non-default score profiles** (v5.17,
  DASH-06) — a dashboard-launched scan's `list_scans` call site now passes the same `calibration`
  its sibling call site already did, so `strict`/`balanced`/`lenient` dashboard scores match their
  CLI scorecards.
- **SSH scanner silently degraded to banner grabs** (v5.17, TRIAGE-176-03, found during the
  Phase 176 chaos-lab re-run) — `_run_ssh_audit` invoked `ssh-audit` with host and port as two
  positional arguments when the tool accepts one `host:port` target, so the invocation exited 2
  with empty stdout and every SSH scan since the ssh-audit integration shipped had silently lost
  `ssh_audit_json` (and the algorithm data it feeds to the CBOM, QRAMM evidence bridge, hardware
  scanner, and dashboard). Fixed with an argv-asserting regression test; live-verified against the
  chaos lab (0 -> 7218 bytes, 30 algorithms classified).
- **Release toolchain repair** (Phase 177, this release) — a package-name-migration residue left
  three distributions (`quirk` 4.4.0, `qu-i-r-k` 4.10.0, plus an orphan Homebrew-global `quirk`
  4.0.0 editable install) all claiming the `quirk` import package alongside the canonical
  `quirk-scanner`, so `importlib.metadata.packages_distributions()['quirk']` could resolve to a
  stale distribution. Purged, with a new regression guard
  (`tests/test_version.py::test_single_distribution_provides_quirk`) asserting exactly one
  distribution claims `quirk` going forward.

### Changed

- **`run_stats.timings_sec` no longer carries a stale key for a scanner phase that did not run**
  (v5.17, SCOPE-02) — e.g. `broker_scanning` no longer persists with a nonzero value when the row
  count is 0.
- **CHANGELOG and cross-phase references backfilled and repaired** (v5.16, TRACE-01..07) — v5.9
  through v5.14 each gained an entry, v5.13/v5.14 honestly recorded as developed-but-never-released
  rather than silently absent, and 22 stale sibling-phase references were rewritten to their real
  archived paths.
- **Nine UAT cases corrected where the product was right and the case was wrong** (v5.17,
  CASEFIX-01..05) — including `UAT-6-08`'s cryptographically-incorrect claim that Ed25519 is
  quantum-vulnerable, and the `UAT-1-02` false FAIL caused by an unsatisfiable `uat_runner.py`
  version-string match.

## [5.15.0] - 2026-08-26

Lifecycle Tail Drain — Phases 161-163. Note that 5.9 through 5.14 were developed but
never released: their tags were two-component (`v5.9`, `v5.13`, `v5.14`), which never
matched the `v*.*.*` trigger glob in `release.yml`, so no release workflow ran. 5.15.0 is
the first published release since 5.12.0 and carries that accumulated work.

### Added

- **Hardware lifecycle notifications** (Phase 161, HWLC-14) — opt-in email/webhook dispatch
  when a monitored device drifts tier or crosses an EOL/EOS boundary. Gated behind
  `notify_on_hardware_lifecycle` on `NotifyCfg`, reusing the Phase 101 dispatch foundation.
  The trigger is a never-raising advisory hook on `persist_and_reconcile()`'s success path —
  a notification failure can never fail a scan.
- **Vendor PQC status trend surfacing** (Phase 161, HWLC-19) — catalog-level vendor PQC trend
  data rendered in the CLI technical markdown report, the HTML report, the DOCX report, and a
  new section on the `/hardware` dashboard tab, with cross-surface caption parity enforced by
  test. Advisory-only: never contributes to the readiness score, guarded mechanically by
  `vendor-trend-advisory-guard.test.ts`.
- **Scheduled check-in re-probes** (Phase 162, HWLC-20) — `quirk schedule add --check-in`
  puts HWLC-13's lightweight re-probe on a recurring cadence. `--target` becomes optional for
  check-ins (stored as a `(known fleet)` sentinel) and stays mandatory for profile scans. The
  `/schedules` page marks check-in jobs with an advisory chip.
- **Batch-granular discovery resume** (Phase 163, DISC-08) — the chunked discovery loop now
  writes a `discovery:batch-N` checkpoint plus a per-batch cache payload after each completed
  batch, and skips those batches on `--resume-scan-id`. A /16 interrupted at batch 60 of 64
  previously re-probed all ~65,000 hosts on resume; it now re-probes only the ~4,000 in the
  unfinished batches. No new table and no schema change — the existing checkpoint mechanism is
  reused with a structured stage string. Requires no `--cache` flag.

### Fixed

- **SCHED-02: every default-profile schedule died at argparse** (Phase 162) —
  `_dispatch_schedule()` fell back to `schedule.profile or "balanced"`, a *score* profile value
  that `run_scan --profile` rejects. Any CLI-created schedule without an explicit profile was
  recorded "failed" with no reason recorded. Survived three months because the dispatched argv
  was only reachable through `Popen`; `build_scan_argv()` was extracted as a pure function so it
  can be asserted directly. `quirk schedule list` also stopped displaying "balanced" for a null
  profile — a value that is neither valid nor what would actually run.
- **Resumed discovery scans under-reported their own coverage** (Phase 163) — the per-batch
  cache stored only discovered `ports`, so a skipped batch lost the per-host "undetermined"
  ADVISORY records from its liveness pre-pass. A resumed scan reported only the coverage of the
  batches it re-probed live: measured on a 4094-host range, a 3-batches-cached resume reported
  1,014 hosts scanned against 4,034 for an uninterrupted reference. Discovered endpoint counts
  were correct throughout, so the report did not look broken — it looked like a completed
  smaller engagement. `Confidence` is coverage-derived and was depressed by it. Found by human
  UAT, fixed in-phase via a `liveness` key in the batch cache payload.

### Changed

- `operators-guide.md` gains section 13, "Discovery Batch Resume", covering the resume
  mechanism, disk cost, cache data-handling class, and the unchanged-target-scope limitation.

## [5.14.0] - 2026-08-19

Hardware Lifecycle Tail — Fleet Coverage & Forecasting (Phases 157-160). **Developed but never
released**: like v5.13, this milestone's tag (`v5.14`) was two-component, which never matched the
`v*.*.*` trigger glob in `release.yml`, so no release workflow ran and no PyPI publish happened.
The last version actually published to PyPI remains 5.12.0 (2026-08-14); `pyproject.toml` stayed
at `5.12.0` throughout. The code shipped to `main` and is in use — only the release step never
fired. 5.15.0 was the first published release since 5.12.0 and carries this work forward.

### Added

- **Drift-event retention purge** (Phase 157, HWLC-16) — a table-wide calendar-cutoff sweep bounds
  `hardware_drift_events` growth via a new `hardware_drift_event_retention_days` config field.
- **EOL/Tier Forecast narrative** (Phase 157, HWLC-18) — a hedged, catalog-cited 12-month EOL/tier
  forecast renders in the CLI markdown report, the HTML report, and the DOCX report, backed by a
  new `quirk/scanner/hardware_forecast.py` engine wired behind the advisory-only firewall.
- **`persist_and_reconcile()` shared chokepoint** (Phase 158) — sensor-scanned segments now reach
  the console's drift history exactly like console-direct scans; both `run_scan.py` persist sites
  and the sensor `_ingest_envelope()` path delegate onto one function, and `hardware_devices` was
  added to the sensor push envelope so sensor-side hardware findings round-trip into drift history.
- **Lightweight check-in re-probe mode** (Phase 159, HWLC-13) — `--check-in` re-probes only
  already-known devices without running a full scan.
- **Vendor-level PQC catalog status tracking** (Phase 160) — a new event-sourced table tracks
  vendor PQC catalog status changes over time; a single-host confirmation-gate domination design
  flaw was caught by research before implementation began. The `GET /api/hardware/vendor-trends`
  presentation layer was intentionally left unwired in this milestone per locked scope (wired in
  Phase 161's HWLC-19 in the subsequent v5.15.0 release).

### Fixed

- A session-rollback data-loss bug in Phase 158's persist path and a dashboard surface silently
  dropping a backend-serialized field in Phase 159 were both caught and closed via this
  milestone's code-review → fix → re-review cycle on every phase.

## [5.13.0] - 2026-08-15

Continuous Hardware Lifecycle Monitoring (Phases 154-156). **Developed but never released**: its
tag (`v5.13`) was two-component, which never matched the `v*.*.*` trigger glob in `release.yml`,
so pushing it matched nothing and fired no release workflow — no run, no failure, no signal.
`v5.13` was never even pushed to origin. The last version actually published to PyPI remains
5.12.0 (2026-08-14); `pyproject.toml` stayed at `5.12.0` throughout this milestone, so even the
tag string is wrong. The code shipped to `main` and is in use — only the release step never fired.

### Added

- **Stable hardware identity across re-IP/DHCP** (Phase 154, HWLC-01/HWLC-02) — a secondary SSH
  host-key-fingerprint match key lets a device survive a DHCP lease change or re-IP; honest
  `probe_status` classification (success vs. failed) distinguishes a confirmed re-probe from a
  timeout, and failed re-probes no longer erase last-known-good device state. A new
  `hardware_history_retention_days` config field (default 180) bounds history growth, purged
  inside the same persist transaction.
- **Two-scan drift-reconciliation engine** (Phase 155) — `hardware_drift.py` compares consecutive
  scans of the same device and surfaces CNSA 2.0 tier crossings, PQC/bridge-mitigation shifts,
  EOL/EOS proximity, and CVE deltas as four distinct, N-of-M-confirmed event types, backed by a new
  `hardware_drift_events` table and visible on the `/hardware` and `/compare` dashboard tabs and in
  HTML/DOCX reports as structurally separate advisory content.
- **Opt-in recurring OT/ICS re-probing** — recurring Modbus/BACnet re-probing requires explicit
  opt-in plus a hardcoded 168-hour cadence floor, closed by an independent `/gsd-secure-phase`
  review (19/19 threats, 0 high-severity findings).

## [5.12.0] - 2026-08-14

Release & Verification Integrity (Phases 148-153). The real, published `v5.12.0` release —
PyPI + Windows operator zip + GitHub Release — closing the release-pipeline debt that had
accumulated since v5.9's silent tag-glob failure.

### Added

- **Release dry-run + tag-hygiene guards** (Phase 148, RELEASE-01/02/03/04) — `release.yml`
  gained a `workflow_dispatch` dry-run trigger and tag-ref guards; a scheduled tag-hygiene
  workflow with a seeded historical baseline (`.github/tag-hygiene-baseline.txt`) detects
  malformed version tags going forward; a Windows release asset gap from v5.11.0 was closed.
- **Suite-wide skip/xfail visibility** (Phase 149, SUITE-01) — the AST walker used to audit the
  test suite was extended to detect `skip`/`xfail` decorators, surfacing previously invisible
  disabled coverage.
- **Gating Linux full-suite CI job** (Phase 150, SUITE-02/03) — a green, gating full-suite CI job
  on Linux, plus idempotent per-profile chaos-lab certificate generation so cert expiry no longer
  silently rots CI.
- **Phase-completion artifact gate** (Phase 151, ARTIFACT-01/02/03/04) —
  `scripts/verify_phase_gates.py` plus a `.githooks/pre-commit` wrapper enforce that
  VERIFICATION.md/VALIDATION.md/UAT-SERIES.md artifacts exist before a phase can close, and a
  `check_destructive_archive()` guard prevents an unchecked `phases.clear` from silently deleting
  live phase directories (closing the incident that lost ~39 of ~58 v5.11 phase artifact files).
- **Segmented-network chaos lab profile** (Phase 152, DISC-09/10/11) — a new gateway profile plus
  a live-fire smoke test; the interactive nmap-discovery-first prompt now defaults to Y; the
  Phase 144 nmap timing artifact was empirically confirmed to not reproduce.
- **Actual tag cut** (Phase 153, RELEASE-01) — the real `v5.12.0` tag proving the repaired
  pipeline end-to-end.

## [5.11.0] - 2026-08-11

Discovery at Scale + Backlog Drain (Phases 144-147). Made large (>1024-host) range scans reachable
end-to-end from the dashboard's nmap-discovery path.

### Added

- **Chunked discovery core** (Phase 144, DISC-01/02) — lazy host-expansion and chunking helpers in
  `target_expander.py`, a sequential per-batch nmap discovery loop with per-batch failure
  isolation, and a `discovery` `ScanCheckpoint` stage for resumability.
- **TCP-SYN/ACK liveness pre-pass** (Phase 145, DISC-03/04) — `run_nmap_liveness_check()` with
  explicit privilege-fallback detection, wired into the discovery batch loop ahead of full probing.
- **Batch progress, scaled timeouts, and undetermined-host disclosure** (Phase 146,
  DISC-05/06/07) — `scan_jobs` gained discovery batch-progress columns rendered live on the
  scan-job page; discovery timeouts scale with batch size; hosts that could not be determined
  live/dead are now disclosed across markdown/HTML/DOCX report surfaces instead of silently
  dropped.
- **Backlog drain — lifecycle & ledger tail** (Phase 147) — OT/ICS fingerprinting now runs ahead
  of the SSH-stage if/else so it is no longer skipped; a curated BACnet vendor-ID + model-family
  resolution catalog was added and wired into the hardware scanner; the default CORS allowlist
  became port-aware.

4 phases, 16 plans, 11/11 requirements, audit `passed`.

## [5.10.0] - 2026-08-03

Hardware Lifecycle Depth (Phases 139-143). Closed out the Hardware Compatibility & Lifecycle
Remediation arc opened in v5.7/v5.8.

### Added

- **SNMPv3 auth+priv support** (Phase 139) — a `SnmpV3Credential`-driven v3→v2c→none probe ladder
  wired into the fingerprint waterfall, with SNMPv3 version/protocol fields projected through the
  report writer, dashboard route, and CBOM Pass 4.
- **SNMP-confirmed bridge mitigation** (Phase 140, BRIDGE-01..05) — a bounded ARP-table walk probe
  (v2c + v3) confirms an upstream TLS terminator mitigating a quantum-vulnerable on-device cipher,
  surfaced as a Bridge Status badge on the `/hardware` dashboard tab and in HTML/DOCX reports.
- **OT/ICS Modbus/BACnet fingerprinting** (Phase 141, OTICS-01..06) — Modbus/TCP FC43/14 and
  BACnet/IP Who-Is/I-Am + ReadProperty fingerprint probes, gated behind `--enable-modbus` /
  `--enable-bacnet` CLI flags and a new `otics` chaos-lab profile with fragile Modbus/BACnet
  simulators. Required two post-ship gap-closure rounds after a live checkpoint caught a deeper
  orchestration bug the plan-checker had missed.
- **Advisory-only firmware CVE correlation** (Phase 142, CVE-01..04) — a curated
  `quirk/scanner/hw_cve.py` correlation module plus a `quirk cve status` CLI command; per-device
  CVE annotations render in HTML/PDF/DOCX reports and as CBOM `quirk:hw-cve-*` properties.
- **Dashboard & security tail** (Phase 143, TAIL-01..04) — a `ScanDateBadge` in the sidebar, a
  `target_trust.py` allowlist matcher (`SecurityCfg.trusted_targets`) wired into CLI and dashboard
  entry points, and Windows sensor exe self-test signing wired pre-zip.

36 plans, 23/23 requirements satisfied, tech_debt disposition (0 blockers, 4 tracked non-blocking
items).

## [5.9.0] - 2026-07-30

Documentation Audit & Living Docs System (Phases 135-138 + 138.1/138.2).

### Added

- **Full documentation audit against v5.4-v5.8** (Phase 135-138) — README, getting-started,
  architecture, operators-guide, and report-interpretation refreshed; a net-new
  `docs/admin-guide.md` added (ADMIN-01/02/03); the chaos-lab `hwcompat` profile documented; a
  permanent doc-hygiene checklist embedded in `CLAUDE.md`.
- **Hardware Inventory report section** (Phase 137, OPS-04) — `docs/report-interpretation.md`
  gained a §10 Hardware Inventory section documenting the DEVICE/FIRMWARE component hierarchy.

### Fixed

- **CORE-04 tier-inversion** (Phase 138.1) — corrected an inverted CNSA 2.0 tier semantics
  description in `architecture.md`.
- **LIVE-03 vault re-sync** (Phase 138.2) — the Obsidian vault guide copies were re-synced after
  drifting from their `docs/` source during the audit.
- **Six write-review corrections in `architecture.md`** (Phase 135, WR-01..06) — fabricated
  migration function names, an inverted crypto-bridge trust-model description, a stale module
  path, an outdated dashboard route count (9→19), an outdated backend route module count
  (4→10, missing the `HardwareFinding` DTO), and a hardcoded platform-version string were all
  corrected to match the shipped codebase.

16/16 requirements satisfied, tech_debt disposition (deferred human-UAT only, no content gaps).

## [5.8.0] - 2026-06-16

### Added

- **SNMP hardware fingerprinting** (Phase 133) — pysnmp 7 HLAPI 3-OID probe (sysDescr / sysName / sysObjectID) with sysdescrparser dual-path parsing (structured MIB + regex fallback) to extract vendor, model, and hardware family from raw SNMP responses. Signal cascade ordering: SSH banner → HTTP management interface → SNMP (last resort, requires read-only community string). New `[hw]` extras group (`pysnmp`, `sysdescrparser`); **not included in `[all]`** — opt-in required (`pip install 'quirk-scanner[hw]'`). Cisco IOS chaos-lab profile added on port 20223.
- **CBOM DEVICE/FIRMWARE component hierarchy** (Phase 134) — hardware endpoints promoted to a CycloneDX `ComponentType.DEVICE` parent component with a `ComponentType.FIRMWARE` child; separates the hardware platform from its firmware crypto posture in the CBOM graph. Dashboard "Hardware Inventory" section added to the CBOM tab. Hardware inventory is advisory-only and does not contribute to the quantum-readiness score.

## [5.7.0] - 2026-06-14

### Added

- **Hardening + Hardware Compatibility milestone** (Phases 123–129) — SSRF cluster hardening across all outbound HTTP surfaces, scoring correctness fixes (clamp/aggregation alignment), and full audit drain of the 2026-05-27 codebase audit findings.
- **Hardware fingerprinting via SSH/HTTP banner** — SSH host-key banner and HTTP management-interface response classify network hardware vendor, model, and CNSA 2.0 remediation tier (quantum-safe / PQC-migration-required / quantum-vulnerable). Crypto-bridge detection identifies hardware devices where an upstream TLS terminator mitigates a quantum-vulnerable on-device cipher suite.

## [5.6.0] - 2026-06-12

### Added

- **Public launch** (Phase 119–120) — QU.I.R.K. is now an open-source public repository on GitHub with branch protection on `main` and `windows-sensor-smoke` enforced as a required CI status check. A full git-history secret scan (gitleaks, 0 findings across 2652+ commits) preceded the visibility flip; Actions SHA-pinning (all 30 uses:) and SECURITY_CHECKLIST canonicalization completed the posture sweep (Phase 120).
- **Windows production build — frozen sensor binary** (Phase 117) — production PyInstaller `--onedir` build of the QUIRK sensor on `windows-latest` CI; `quirk.exe --version` and `quirk.exe --help` confirmed on a runner with no Python installed; data-file and hidden-import set locked from the WINPKG-01 spike.
- **Windows packaging + Scheduled Task installer** (Phase 118) — zip + PowerShell `install.ps1` / `uninstall.ps1` pair; registers a Windows Scheduled Task for periodic sensor cadence; frozen sensor passes Phase 113 per-sensor Bearer-token wire contract in E2E CI; Windows zip published as a GitHub Release asset alongside PyPI/GHCR/Homebrew. (Unsigned — Authenticode deferred.)
- **Port-scope discovery control** (Phase 121) — dashboard scan-new form offers four port-scope options (Common TLS / Top 1000 / All ports / Custom); nmap discovery decoupled from the hardcoded 6-port TLS list; wide-scope jobs hard-fail without nmap rather than silently using 6 ports; custom port specs cap at 2048 expanded ports with strict nmap-style parse/validation; `GET /api/jobs/{id}/result-summary` returns an explicit zero-endpoints completion signal so stale data is never displayed.

### Fixed

- **Phase 122 tech-debt sweep** (11 audit items from 2026-05-27 codebase audit):
  - CR-01: Phantom +20 TLS-enum confidence bonus guarded on `tls_count > 0` — zero-TLS scans no longer receive unearned coverage credit (commit c60d1bd).
  - CE-01: AKS scanner now emits an advisory finding (K8S-03 invariant) instead of silently returning `[]` when valid credentials yield an empty cluster list (commit c20245e).
  - CE-02: `safe_str` base64 redaction regex tightened with a negative lookbehind + first-char guard; ARNs and resource IDs no longer over-redacted (commit ef6aeab).
  - CE-03: Vault PKI SHA-1 reason field always populated when detected, even on dual-weakness (RSA+SHA-1) certificates (commit ef6aeab).
  - CE-05: Engine safe-mode concurrency default aligned to 200 baseline — was erroneously 100 (a 2× divergence) (commit ef6aeab).
  - QC-01: Explicit `int()` cast on QRAMM `suggested_answer` — eliminates silent SQLite float→integer coercion (commit b14cdd9).
  - QC-04: `compute_overall_score` itself now clamped at 4.0 — prior BL-01 fix was router-only (commit b14cdd9).
  - QC-05: Compliance staleness gate moved to production code path (`check_compliance_staleness()` in `quirk/compliance/__init__.py`); malformed `last_verified` dates raise `RuntimeError` instead of silently continuing (commit 8539f99).
  - WR-01: `md_cell` now strips DEL (0x7f) and C1 control range (0x80–0x9f); previously kept by `c >= "\\x20"` guard (commit eba210a).
  - WR-06: `html_renderer` no-`exec_content` fallback reads canonical `score["score"]` key, not the non-existent `"total"` key (commit eba210a).
  - Stub-label: AWS and Azure connector prompts in `quirk/interactive.py` confirmed production-grade (stub labeling already absent from prior phase work).

### Misc

- Windows distribution is unsigned — Authenticode code-signing deferred to a future spike (needs certificate + CI secret handling).
- Phase 120 git-history rewrite: 12 sensitive path categories stripped from history; 989 → 901 tracked files, 6260 → 2952 commits after empty-commit pruning.

## [5.5.0] - 2026-05-27

### Added

- **Per-sensor authentication & revocation** (Phase 113) — distributed-mode sensors now enroll with opaque Bearer tokens individually issued and individually revocable via `quirk revoke-sensor`; new `revoked_at` migration on the sensors table; console rejects requests from revoked tokens.
- **Failure-isolated auto-merge** (Phase 114) — when one sensor fails mid-scan, the console merges the remaining successful results into a CBOM and final score rather than discarding the batch; operators guide §8.9 documents the partial-merge contract.
- **Weak-TLS chaos-lab target** (Phase 115) — added intentionally-weak TLS profile to widen scanner regression surface; live-UAT stabilization sweep cleared 4 follow-up items.

### Fixed

- Phase 114 inverted revoked-filter caught in code review pre-ship.
- Phase 115 cron crash on absent schedule resolved.
- Phase 116 over-broad hard-gate narrowed.

### Misc

- Windows packaging spike (Phase 116) — onedir frozen sensor build confirmed GO via live windows-latest CI run.

## [5.4.0] - 2026-05-26

### Added

- **Distributed on-prem scanner** (Phases 106–112) — sensor / console architecture: scan-per-segment on isolated sensors, push findings to a central console, merge into one CBOM + final score (Option A merge: keep newest-per-fingerprint, never rewrite `scanned_at`).
- **`enroll` + `--sensor-id` CLI surface** for sensor-to-console pairing.
- **`crypto.internal` hostname-alias** pattern for same-subnet docker compose validation (compose forbids same-subnet networks; alias works around).
- **Sensor SSRF mitigation** corrected to allow internal console targets while still blocking external SSRF paths.

### Fixed

- Discarded CBOM artifact on partial-success scans (caught by code review, not unit verification).
- `_run_local_scan --output` path resolution (caught by live E2E).

## [5.3.0] - 2026-05-25

### Added

- **Notification fan-out** (Phase 101) — webhook + email + Slack dispatch on schedule completion or finding severity threshold.
- **SIEM CEF dispatch** (Phase 102) — Common Event Format export for Splunk / QRadar / ArcSight ingestion.
- **Jira / ServiceNow ticketing** (Phase 103) — automatic ticket creation on high-severity findings with secret-scrubbing applied to ticket bodies.
- **Dashboard token auth** (Phase 105) — bearer-token gate on dashboard API to prevent unauthenticated query of stored scans.

### Fixed

- Fingerprint formula corrected to `SHA256(host:port::title)` for finding deduplication.
- Shared SSRF-safe / secret-scrubbing layer (Phase 101 anchor) unifies outbound HTTP across notification / SIEM / ticketing surfaces.

## [5.2.0] - 2026-05-24

### Added

- **Consulting-grade reporting** (Phases 97–100) — one shared content model drives CLI markdown, HTML, PDF, and new DOCX renderers; eliminates render-divergence across surfaces.
- **DOCX renderer** (`quirk/reports/docx_renderer.py`) — client-deliverable Word format with consultant-editable narrative blocks.
- **Code-signing endpoint evaluation** — LDAP+TLS-EKU based codesign certificate posture wired into agility scoring.

### Fixed

- CLI score sourcing aligned with executive narrative content (logged backlog item v5.2-TD-1 closed in v5.3).

## [5.1.0] - 2026-05-22

### Added

- **Authenticated scanning** (Phases 93–96) — ephemeral credentials for JWT API + cloud connector scans; no long-lived secret storage in scheduled scan rows.
- **Query-param API-key CLI flag** + JWT-scanner URL credential consumption (Phase 93 D-1, full delivery in 93 not 94).
- **Code-signing posture** (Phase 95) — LDAP+TLS-EKU only; fuzzing non-TTY hard-abort guard; schemathesis excluded from `[all]` extra.
- **Agility subscore** absorbs codesign signals; no separate 7th subscore.

### Fixed

- SCORE_WEIGHTS walks 283 → 293 → 299 → 303 across the v5.1 milestone.


## [5.0.0] - 2026-05-22

### Added

- Added four weak-TLS chaos-lab profiles (postgres-tls port 39432, redis-tls ports 39380/39379, kafka-tls ports 39093/39092, grpc-tls port 39443) with intentional RSA-2048 / RSA-KX ciphers, plus a Go gRPC multi-stage Docker build with empirically-confirmed sslyze ALPN-h2 compatibility (LAB-03 SMTP STARTTLS closed as already covered by the email profile). (v5.0-89)
- Added OQS-nginx PQC-hybrid chaos-lab profile (port 39444) serving TLS 1.3 with X25519MLKEM768 hybrid KEM and ML-DSA-65 certificate (digest-pinned openquantumsafe/nginx image, sha256:6ca18ac6); live openssl s_client probe detects X25519MLKEM768 group negotiation; agility scoring gains an agility_pqc_hybrid_bonus weight of +8.0 that anchors the scoring ceiling for post-quantum readiness. (v5.0-90)

### Fixed

- Added six-subscore N/25 decomposition block to CLI markdown, executive markdown, and HTML/PDF report surfaces so reviewers can see per-category scores alongside the overall readiness number; CBOM builder now emits affirmative coverage-note properties for five formerly-zero-algorithm profiles (database, registry, source, ssh-weak, storage-s3) closing Phase 42 OBS-1; forward-locking orthogonality and render-parity tests lock the single scoring engine as invariant. (v5.0-88)

### Misc

- v5.0-87, v5.0-91


## [4.10.1] - 2026-05-22

### Fixed

- Overall readiness no longer caps at 100 on real scans. The previous aggregator summed six 0–25 subscores and clamped at 100, masking real posture issues. Overall readiness is now `int(round(sum_of_subscores / 1.5))`; dashboard subscore radials now render against `maxValue=25` so a perfect category shows green and a depleted category shows red.

  **Before / After (canonical example):**

  | Subscores | Sum | Overall (before) | Rating (before) | Overall (after) | Rating (after) |
  |-----------|-----|-----------------|-----------------|-----------------|----------------|
  | 25+25+23+3+25+19 | 120 | **100** | EXCELLENT | **80** | GOOD |

  Old stored scores will display lower after upgrade. The underlying per-category penalty math is unchanged — only the aggregation and dashboard scale are corrected. To refresh a stored score, re-render or re-scan. (v4.10.1)


## 4.4.0 - 2026-04-29

**Milestone:** v4.4 Data in Motion — full release notes: [docs/release-notes/4.4.0.md](docs/release-notes/4.4.0.md)

### Added

- **Email protocol scanning** (Phase 32, EMAIL-01..12): SMTP/SMTPS, submission, IMAP/IMAPS,
  POP3/POP3S TLS posture with STARTTLS-stripping detection on port 25, weak-cipher
  detection on email TLS endpoints, and a new `email` Docker chaos lab profile (Postfix +
  Dovecot with intentionally weak TLS).
- **Message broker TLS scanning** (Phase 33, KAFKA-01..04, RABBIT-01..05, REDIS-01..03,
  BROKER-LAB-01/02): Kafka (9092/9093/9094), RabbitMQ AMQPS (5671) + management API (15672),
  Redis TLS (6380), Azure Service Bus AMQPS (5671), AWS SQS HTTPS (443). Plaintext-listener
  HIGH findings for all three local broker types. New `broker` Docker chaos lab profile
  (Kafka + RabbitMQ + Redis with weak TLS configs).
- **Data-in-motion intelligence** (Phase 34, MOTION-01..04): six new `motion_*` evidence
  counters in the intelligence summary, three new `motion_*_ratio` scoring weights with
  profile multipliers (strict / balanced / lenient), and a `data_in_motion` 6th subscore
  alongside `tls`, `ssh`, `api`, `identity`, and `data_at_rest`. Legacy scans without
  motion keys preserve full credit (D-12 backward compatibility).
- **Motion CBOM integration** (Phase 35, CBOM-01..04): email and broker TLS endpoints
  generate Pass-1 algorithm components with quantum-safety classification; plaintext-only
  endpoints (`KAFKA-PLAIN`, `AMQP-PLAIN`, `REDIS-PLAIN`, `SMTP-STARTTLS`) are excluded from
  Pass-2/Pass-3 to prevent hollow certificate entries. AMQPS/Azure-ServiceBus passes
  through the default-TLS branch unchanged.
- **Dashboard Motion tab** (Phase 36, DASH-01..05): new `/motion` React route with email
  and broker surface sections, a "Data in Motion" line on the executive summary card, and
  a `motion_findings` field on `/api/scan/latest`.
- **`[motion]` meta-extra** (Phase 37, INFRA-02): `pip install quirk[motion]` is now the
  single happy path; pulls in `quirk[email]`, `quirk[broker]`, and `quirk[kafka]` flat
  sub-extras. Each remains independently installable.
- **INFRA-03 Nyquist coverage** (Phase 37): new `tests/test_infra03_nyquist_coverage.py`
  module with 18 explicit tests — 6 scanner entry points × happy / refused / plaintext-only.
- **Version-regression lock** (Phase 37, INFRA-01): new `tests/test_version.py` asserting
  `quirk.__version__`, CBOM `PLATFORM_VERSION`, report `PLATFORM_VERSION`,
  `INTELLIGENCE_VERSION`, and `IntelligenceCfg.intelligence_version` all read 4.4.0.

### Changed

- **Version bumped to 4.4.0** across `quirk/__init__.py`, `pyproject.toml`,
  `quirk/cbom/builder.py` (CBOM tool metadata), `quirk/reports/writer.py` (report header),
  and `quirk/config.py` `intelligence_version` default.
- **`pyproject.toml [project.optional-dependencies]`** restructured: `motion` is now a
  meta-extra over `email` (no non-core deps), `broker` (`redis>=5.0`), and `kafka`
  (`kafka-python>=2.0`).

### Fixed

- Stale `PLATFORM_VERSION = "4.2.0"` and `INTELLIGENCE_VERSION = "4.2.0"` in
  `quirk/reports/writer.py` (carried over since v4.2) now reflect the current 4.4.0 platform
  version.
- Stale version-regression assertions in `tests/test_packaging.py`,
  `tests/test_v41_gap_closure.py`, and `tests/test_cli_correctness.py::test_version_consistency`
  bumped from 4.1.0/4.2.0 to 4.4.0 (Plan 37-04 sweep).
- Five legacy `quirk scan` CLI references in `docs/UAT-SERIES.md` (lines 1526, 3866, 4772,
  4833, 4835) replaced with the modern `quirk --config` invocation.

### Documentation

- This CHANGELOG, sourced from each phase's SUMMARY.md.
- `docs/release-notes/4.4.0.md` standalone narrative.
- `docs/UAT-SERIES.md` updated with v4.4 test cases (per Phase 37 close-out).
- Per-phase `VALIDATION.md` files for phases 32, 33, 34, 35, and 37 all read
  `nyquist_compliant: true` and `wave_0_complete: true`. Phase 36's flip is deferred
  pending an unrelated SAML scan-window regression (ISSUE-3 from Phase 24).

---

*Earlier milestones: see `.planning/milestones/v4.3-ROADMAP.md`, `v4.2-ROADMAP.md`,
`v4.1-ROADMAP.md`, `v3.9-ROADMAP.md` for the full historical record. v4.4 is the first
milestone with a top-level CHANGELOG.md.*
