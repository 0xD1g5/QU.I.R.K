# QU.I.R.K. Report Interpretation Guide

## 1. Introduction

This guide maps every number, label, and finding in a QU.I.R.K. report to plain English. Use the reference tables offline to prepare for client conversations, and the **Client Conversation** sideboxes during a live meeting when a client asks "what does this mean for us?"

---

## 2. Quantum-Readiness Score

The Quantum-Readiness Score is a single integer from 0 to 100. It summarizes your organization's cryptographic posture across up to six domains: how clean your network is from a cryptographic hygiene standpoint, whether your TLS is up to modern standards, how trustworthy your certificates are, how well-positioned you are to migrate algorithms when the quantum timeline arrives, and how well stored data (data at rest) and data in transit over email and message brokers (data in motion) are protected. A domain the scan had no evidence for is left out of the score rather than counted (see §3.6).

| Score | Rating | What It Means |
|-------|--------|---------------|
| 85–100 | EXCELLENT | Cryptographic posture is strong. Minor gaps exist but pose low near-term risk before quantum timelines. |
| 70–84 | GOOD | Solid posture with addressable gaps. Prioritized improvements recommended within 12 months. |
| 55–69 | MODERATE | Material gaps present. A remediation roadmap is needed and should begin within 90 days. |
| 35–54 | FAIR | Significant exposure. Executive attention and funded remediation required. |
| 0–34 | POOR | Critical gaps. Urgent remediation required before quantum-timeline milestones. |

> **Client Conversation — Quantum-Readiness Score:**
> "Your score of [X] puts you in the [RATING] band. In practical terms, this means [plain-English for that band]. The score reflects up to six dimensions: how clean your network is from a cryptographic hygiene standpoint, whether your TLS is up to modern standards, how trustworthy your certificates are, how well-positioned you are to migrate algorithms when the time comes, and how well your stored data and your data in transit are protected where we scanned them. We'll walk through each dimension."

**The table above shows the band a score maps to.** An open CRITICAL finding limits the score
itself, not only the band: a scan with at least one open CRITICAL finding scores 34 or lower, which
is `POOR`, and five or more score 25 or lower (see §3.6 for the ceilings). That holds for the
headline score in the reports and on the dashboard's Executive page, scan history and Compare page.
The same ceilings hold on the trend timeline, `/api/trends`, the multi-sensor merge and the
per-segment scores (§3.6). On reports from before
scoring v3 the same protection was a band-only floor, so an 89/100 score could read `FAIR` rather
than `EXCELLENT` — see §19, "The Severity Floor," for both behaviours.

---

## 3. The Six Subscores

Each subscore is worth 0–25 points. The headline Quantum-Readiness Score (0–100) is computed from the subscores of the domains that were actually assessed, rescaled to 0–100 (see §3.6). The subscore key names used in the report output are: `hygiene`, `modern_tls`, `identity_trust`, `agility_signals`, `data_at_rest`, and `data_in_motion`. §3.1–§3.4 describe the first four; §3.5 describes the last two. The impact figures in the §3.1–§3.4 tables are maximums. Under scoring 4.0 a count-based driver costs `weight × min(1, count / 40) ^ 0.5`, where `count` is the number of affected endpoints or certificates, so it reaches its maximum at 40 and does not depend on what share of the scan they are: 10 expired certificates cost 14 × √(10/40) = 7.0 of 14 points whether the scan observed 20 certificates or 2,000. Adding healthy endpoints cannot lower a penalty. The reference count of 40 (`N_REF`) is an anchor, not a fitted value: it is the size of the project's calibration estates, so they keep the scores they had under scoring v3, and only the dependence on estate size is removed.

**Small estates.** Because the curve counts weaknesses rather than taking their share, a weakness on a very small estate costs less than its share would suggest. A scan of one endpoint that is a plaintext HTTP service scores hygiene 22 under scoring 4.0 (25 − 18 × √(1/40) = 22.15), where scoring v3 gave it 7 (the full 18-point penalty for 1 of 1 endpoints affected). Read a small scan's subscores with that in mind.

**Newly assessed domains.** Adding healthy endpoints to a domain that is already assessed does not raise the score, and assessing a new domain that turns out clean does not raise it either. The three endpoint domains (hygiene, modern TLS and crypto agility) set the level; each other assessed domain (identity and trust, data at rest, data in motion) can only take points away, by its own shortfall from 25. A clean first result in a domain that was not assessed before therefore leaves the score where it was, and a weak one lowers it. Measured on the project's calibration estates, one clean SMTP-STARTTLS result left their scores at 74, 42 and 19 while the domains assessed went from 5 to 6; the same result with a weak email cipher lowered them to 73, 41 and 18.

### 3.1 Hygiene (0–25 points)

Hygiene measures whether your services are using encryption in the first place. It captures plaintext HTTP exposure, HTTP misconfigured on TLS-designated ports, and endpoints whose probe recorded an error.

| Driver | Max Impact | Trigger |
|--------|-----------|---------|
| Plaintext HTTP exposure | −18 pts | HTTP services responding on non-TLS ports |
| HTTP on TLS-designated ports | −16 pts | HTTP found on ports expected to serve TLS (by default 443, 4433, 5001, 8443, 9443 and 10443, plus any `scan.tls_designated_ports` you configure) |
| Scan errors | −6 pts | Number of scanned endpoints whose probe recorded a scan error (for example a TLS handshake that failed or timed out), saturating at 40. Closed ports, hosts that did not answer the liveness check and advisory rows (a skipped connector, a missing tool, an unreached broker target) are not scanned endpoints and are not counted; some of them still count toward the confidence rating (§17), never toward this score |

> **Client Conversation — Hygiene:**
> "Hygiene measures whether your services are using encryption in the first place. A low score here often means HTTP services are publicly accessible — not a quantum problem, a basic security problem. We recommend addressing these before the quantum migration work."

---

### 3.2 Modern TLS (0–25 points)

Modern TLS measures whether your encryption is current. Legacy TLS versions (1.0 and 1.1) were formally deprecated by the IETF in RFC 8996 and have known weaknesses. Services that blocked the assessment also contribute to a lower score.

| Driver | Max Impact | Trigger |
|--------|-----------|---------|
| Legacy TLS versions allowed | −14 pts | TLS 1.0 or 1.1 accepting connections, or a server that offers only SSLv2 or SSLv3 |
| Unknown open services | −6 pts | Open ports that didn't respond to TLS, HTTP, or SSH |
| Assessment visibility blockers | −5 pts | The same number of endpoints with a recorded scan error, saturating at 40, weighted separately because it also limits how much of the TLS posture could be assessed |

In 5.28.0, the error recorded when source code scanning cannot run (see *Scan Coverage* below) counts as a scan error here, so a scan that sets `source_targets` scores lower on Hygiene and Modern TLS than the same scan without `source_targets`.

> **Client Conversation — Modern TLS:**
> "Modern TLS measures whether your encryption is current. TLS 1.0 and 1.1 have known weaknesses and were formally deprecated by the IETF in RFC 8996. If this score is low, some of your services are still advertising support for these versions — which needs to be addressed regardless of the quantum timeline."

---

### 3.3 Identity Trust (0–25 points)

Identity Trust measures certificate and identity-protocol health. This subscore captures expired and self-signed certificates (which cause browser warnings and break trust chains), weak Kerberos, SAML, DNSSEC, S/MIME and AD CS configurations where those scanners ran, and rewards services that enforce mutual TLS (mTLS). A Kerberos result with no encryption-type data does not count as identity evidence: a placeholder row, an unreachable or never-probed KDC, or a KDC error reply leaves Identity Trust unassessed unless something else assesses it. The impact values in the §3.1–§3.4 tables are the default (balanced) profile weights.

A Kerberos target written as an IP address is never scanned under the address as its realm (Phase 266). The scanner asks the KDC for the realm over TCP and then UDP, then reads it from the directory. When neither names one, the target gets a `kerberos-unreachable` coverage row with `realm` empty. Its reason says what happened. "the KDC did not answer: the target is an IP address, nothing replied on TCP or UDP port 88, ..." means nothing replied, so check that the host runs a KDC and is reachable. "realm unknown: the target is an IP address, the KDC reply did not name a realm, and the directory did not expose one; use the KDC's host name" means the KDC replied without a realm. Either reason lists the steps tried. That row is not identity evidence, and it counts as a scan error (category `exception`, the same as a KDC error reply), so it lowers coverage, confidence and the scan-error count, and adds a Trends outage, rather than lowering the identity score. The target was probed, so the Kerberos phase reads "ran" and the report does not say the entry was refused or never probed. The fix is to list the KDC by host name. Where the realm is found, an IP-address target can now show its encryption types, so weak etypes (RC4, DES) that were hidden behind a principal-unknown row can appear and lower the score.

A Kerberos target written as a host name is first tried under its last two labels as the realm. A domain controller in a child domain (`dc.ad.corp.com` serving `AD.CORP.COM`) answers that with a wrong-realm or unknown-principal error, so the scanner asks the same host for the realm its reply names, then the realm its placeholder reply and the directory's rootDSE name, then its own parent domain, and reports the realm that answers. It is reported once, under that realm. If no realm answers, the first row stays and the realms tried are stored with it. If a realm the host itself named answers "principal unknown", that row is reported under that realm, so a probe principal that does not exist is not hidden behind a wrong-realm error; set `kerberos_probe_principal` to an account that exists. The extra requests appear as failed ticket requests in the domain controller's log. If a realm the host itself named could not be reached (no reply, or no time left before the target's deadline), the scan reports an error that names the realm (on the reported row, or as one extra row when another realm on the host gave encryption types): it counts as one scan error and shows as the INFO "Informational protocol observation" with that text. A Kerberos row that lists no encryption types never proves a weak encryption type is gone, so a later scan that finds only such a row at that host and port does not mark the earlier Kerberos finding as resolved.

| Driver | Max Impact | Trigger |
|--------|-----------|---------|
| Expired certificates | −14 pts | Certificates past their `Not After` date |
| Expiring certificates | −7 pts | Certificates expiring within 30 days |
| Self-signed certificates | −9 pts | Certificates whose subject and issuer are identical |
| mTLS enforcement | +6 pts | At least one service requires mutual TLS (it verifies the client's identity). A presence credit, granted once: further mTLS services add nothing, so scanning more of them cannot raise the score |
| Weak Kerberos encryption types | −10 pts | DES, RC4 or AES-128 Kerberos encryption types detected |
| Weak SAML signing key | −8 pts | SAML metadata signing key rated weak |
| Weak DNSSEC signing or chain of trust | −8 pts | DNSSEC zones signed with a weak algorithm, left unsigned, using NSEC, or whose DS record does not match their keys. A zone counts once however many of its keys are weak, so this driver counts the same zones the DNSSEC findings list |
| S/MIME problems | −2 pts each | Weak S/MIME signing algorithm, expired S/MIME certificate, or weak S/MIME key (three separate drivers). One certificate counts once, also when the directory lists it under two attributes, and a 256-bit EC key is not weak. A certificate is identified by its SHA-256 fingerprint. Rows stored by scans made before 4.3 have no fingerprint and use the serial number, so a second certificate that shares a serial number with the first can stay hidden until the next scan. A scan error row counts nothing |
| AD CS problems | −2 pts each | Weak AD CS template, template misconfiguration, weak CA key or signature (an RSA key under 2048 bits, or a weak hash), or an ESC4/5/7/8 coverage gap (four separate drivers). Only real facts count: a CA or template that is merely named like a weakness costs nothing, and a row that is a scan error is not identity evidence |

**A directory with no AD CS (4.3).** When the directory reports that it has no such container, the target has no certification authority to assess. That is neither a failure nor a pass: its error row and its four coverage-gap rows cost nothing, and they do not make Identity Trust count as assessed. The same directory inside a larger estate is not penalised (an estate that scored 73 with the error row scores 75). If the directory is the only thing in the scan, there is nothing else to measure and the scan has no computed score (see "Score not computed" in section 3.6). A failed bind or a failed read is still a scan error and still costs points.

> **Client Conversation — Identity Trust:**
> "Identity Trust measures certificate health. Expired and self-signed certs cause browser warnings and break trust chains — clients see padlock errors before you even get to quantum risk. The mTLS bonus reflects services that require both parties to authenticate, which is a positive signal for your zero-trust posture."

---

### 3.4 Agility Signals (0–25 points)

Agility measures how ready you are to swap out cryptographic algorithms when the time comes. Every classical certificate key, RSA, ECDSA or EdDSA, is quantum-vulnerable, so scoring 4.0 treats them alike: none of them earns credit, and only post-quantum or hybrid cryptography does.

| Driver | Max Impact | Trigger |
|--------|-----------|---------|
| Unknown service inventory | −6 pts | Services that couldn't be identified |
| Quantum-vulnerable certificate keys (RSA/ECDSA/EdDSA) | −8 pts | At least one RSA, ECDSA or EdDSA (Ed25519, Ed448) certificate key found. A flat penalty, not count-based: one classical certificate needs replacing as surely as forty |
| Certificate key types undetermined | −8 pts | Certificates were observed and at least one was not recognised as RSA, EC, EdDSA or post-quantum: no key type was recorded, or the key type is another algorithm such as DSA (treated as the worst case, the same penalty as a classical key). It applies even when other certificates on the scan are post-quantum: one post-quantum certificate does not excuse the undetermined ones, and the post-quantum credit below is counted separately. When classical keys were also found, the classical penalty applies instead, never both |
| Post-quantum key exchange or certificate key | +8 pts | At least one endpoint negotiated the hybrid post-quantum key exchange X25519MLKEM768, or at least one certificate key is ML-DSA, SLH-DSA or a composite key that includes one (the earlier names Dilithium and SPHINCS+, and Falcon / FN-DSA, count too). A post-quantum or composite key name on a result that carries no certificate, such as a KMS or token-signing key, earns nothing and is not counted as a classical certificate key either. One credit, never both. Only the key exchange lifts the 84 ceiling (§3.6); a post-quantum certificate key alone does not. The TLS scanner records an ML-DSA or SLH-DSA leaf certificate with its key name and expiry date, so that certificate earns the credit and counts as an observed certificate. A scan run from a host whose own OpenSSL is too old to probe the key exchange (older than 3.5) records an advisory instead, and that advisory is not a hybrid detection: it earns no credit here and does not lift the 84 ceiling. The reason is that the scanning host could not test the target, so nothing post-quantum was observed; the advisory names the cause, and re-scanning from a host with OpenSSL 3.5 or later gives a real answer. The evidence counts these advisories as `pqc_probe_inconclusive_count`, which the score does not read |
| Bearer token weak algorithm | −6 pts | Number of assessable endpoints whose bearer token carries a declared algorithm the CBOM classifier rates quantum-vulnerable or does not recognise. RS256, PS256, ES256, EdDSA and HS256 count, and so does a name the classifier does not know (an unrecognised algorithm is never assumed quantum-safe); `ML-DSA-44/65/87` and the SLH-DSA parameter sets do not (a token declaring `alg:none`, or no `alg`, is not counted here: a scan reports it as the CRITICAL finding "Bearer token is unsigned (alg:none)", and `quirk analyze-token` still flags it offline) |
| Code-signing cert weak algorithm | −6 pts | Number of assessable endpoints with a code-signing certificate that the code-signing scanner flagged: a weak algorithm (RSA < 2048-bit, EC < 256-bit, or SHA-1), an expired certificate, or one expiring within 90 days (`agility_codesign_weak_algo_ratio`) |

Two drivers that scoring 4.0 to 4.2 listed here, "OpenAPI plaintext servers" and "Active REST fuzz crypto-posture findings", are gone in scoring 4.3. Each fact was charged twice: once by the driver and once by the severity ceiling of the finding it raises. The ceiling (section 3.6) is now the one charge. A stored OpenAPI or fuzz row that raises no finding moves nothing. A `config.yaml` that still sets either weight (`agility_openapi_plaintext_ratio`, `agility_fuzz_crypto_posture_ratio`) loads without a warning and the value is ignored.

Since scoring v4.2 (Phase 271) REST fuzz results are findings on every surface, not only inventory rows. There are five, with the titles and severities in [`docs/configuration.md`](configuration.md#findings-produced) ("REST Fuzzing"): CRITICAL "JWT algorithm confusion: server accepted a forged HS256 token", HIGH "Weak TLS cipher suites accepted", LOW "Legacy TLS versions allowed (TLS 1.0/1.1)", MEDIUM "HSTS header missing on HTTPS API" and MEDIUM "Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested)". The last one is the `http_creds` row. It is a statement about the spec (an `http://` server plus declared authentication); QUIRK never sends a credential to an `http://` URL to test it. When the same scan also read an OpenAPI spec that declares a plaintext server, that fact is one finding, the HIGH "API spec declares a plaintext HTTP server" (section 5), and the `http_creds` finding is not shown beside it; its credentials fact moves into the HIGH finding's text. Because the fuzzer now sends your `--auth-*` credential on its ordinary HTTPS probes, it reaches endpoints that used to answer 401, so `hsts_missing` and `alg_confusion` rows can appear where earlier scans had none. Since 4.3 the command-line report lists these fuzz findings too, and its score equals the dashboard's: before, a `--fuzz` scan could show a good score and no fuzz finding in the report while the dashboard showed the same scan as POOR.

The "High-impact findings ratio" driver that earlier scoring versions listed here no longer exists. Open CRITICAL and HIGH findings now limit the headline score through the ceilings described in §3.6, not through the agility subscore.

> **Client Conversation — Agility Signals:**
> "Agility measures how ready you are to swap out cryptographic algorithms when the time comes. RSA, ECDSA and EdDSA certificates are all classical, and a quantum computer breaks all of them, so moving from RSA to ECDSA does not make you quantum-ready. What earns credit here is post-quantum or hybrid cryptography: a post-quantum key exchange, or certificates with ML-DSA or composite keys as your CA and clients support them. The count-based drivers in this table measure how many endpoints carry a weakness, not what share of the estate they are, so scanning more healthy services does not make the number look better."

---

### 3.5 Data at Rest and Data in Motion (0–25 points each)

Beyond the four subscores above, two additional domains contribute to the headline score when the
scan actually assessed them: **Data at Rest** (database, object-storage, Kubernetes and vault
encryption posture — fed by the database, storage, Kubernetes and vault connector scanners) and
**Data in Motion** (email and message-broker transport encryption — fed by the email and broker
scanners). Together with the four subscores in §3, these
are the **six domains** referenced throughout §3.6 below. A scan that does not enable or reach
these scanners simply does not assess these two domains — see §3.6 for what that means for the
headline score.

**What the dashboard Data in Motion tab lists for email (Phase 265).** The tab and the report
apply the same rules to each email row:

- A mail probe that was refused, timed out or could not reach the host is not listed. It is
  treated like a closed port.
- "SMTP STARTTLS susceptible to stripping (port 25)" (MEDIUM) appears only when TLS was actually
  negotiated on port 25.
- A mail server that answered without offering STARTTLS shows HIGH
  "Mail service does not offer STARTTLS", with the same description and remediation as the report. Its TLS version and cipher
  cells are blank.
- An email row on which TLS was not negotiated for another reason shows INFO
  "*protocol* TLS not confirmed" (for example "SMTP-STARTTLS TLS not confirmed"). It is never
  described as using TLS, and its description does not claim the server answered: a scan stored
  before Phase 265 can hold a no-route or DNS-failure row here, which never got an answer.

Since Phase 279 the tab also raises weak-suite rows to HIGH and non-PFS mail to MEDIUM, as the Findings list
does, and shows a Finding column and a severity badge on every broker row (§32.4).

**Hosts the email scanner did not probe (Phase 265).** The email scanner probes every host where
the port scan found a TLS listener or any other open port. A target host with no scanned port that
answered is not probed, and the scan names it in INFO
"Email scanner did not probe some target hosts". Treat those hosts as not checked, not as clean. To include a mail-only host, add its mail
ports to `scan.ports_tls` and re-scan.

**Plaintext Redis on any scanned port (Phase 265).** The port-fingerprint stage sends a Redis
PING to ports that do not complete a TLS handshake. A real Redis reply records the port as
plaintext Redis and raises HIGH "Plaintext Redis listener (no auth)" (or, since Phase 277, HIGH
"Plaintext Redis listener" when the reply was `-NOAUTH` or `-DENIED`), instead of MEDIUM
"TLS handshake blocked assessment". This happens even when the broker scanner is off.

These changes move the scores of estates that have a mail server without STARTTLS, an unreachable
mail port or a plaintext Redis listener on a non-default port; the measured movement is in the
CHANGELOG. The readiness score version stayed 4.1 in that release, because the scoring formula did not change and
rows stored before Phase 265 score exactly as before.

---

### 3.6 Coverage, Exclude-and-Rescale, and the Not-Computed State (Phase 188, SCORE-06)

Before Phase 188, an unassessed domain (one your scan configuration or network access never gave
QU.I.R.K. any evidence for) was silently credited a full 25/25 — the same as a domain that was
actually clean. That inflated the headline score and hid the fact that part of the estate was
never looked at. As of scoring v2, this is no longer the case.

**Exclude-and-rescale.** The headline score is now computed only from the domains that were
actually assessed. An unassessed domain neither helps nor hurts the score — it is simply excluded,
rather than contributing a fabricated 25.

**How the assessed domains combine.** The three endpoint domains (hygiene, modern TLS and crypto
agility) are the base; they are assessed together whenever the scan has a scanned endpoint. The
mean of the base subscores is the anchor, and each other assessed domain (identity and trust, data
at rest, data in motion) lowers the score by its own shortfall from 25, spread over all six
domains:

```
anchor         = mean of the assessed base subscores
shortfall(d)   = min(anchor, 25 − subscore(d))      for each other assessed domain d
computed_score = round( max(0, anchor / 25 * 100 − sum of shortfalls / (6 * 25) * 100) )
```

So a clean domain assessed for the first time (shortfall 0) leaves the score where the base put
it, and a weak one lowers it by its own shortfall. When no base domain is assessed (for example a
scan that only ran a cloud connector, which assesses data at rest alone), there is nothing to
anchor on and the score is the plain mean of the assessed subscores,
`round( sum(assessed subscores) / (domains_assessed * 25) * 100 )`. The finding ceilings described
below apply after this step.

**The rollup line.** The rollup arithmetic a report prints, `rollup_sum ÷ divisor = computed`,
uses the divisor `domains_assessed * 25 / 100` (for example, "÷ 1" for a 4-of-6-domain scan) and
the scorer's own pre-cap sum, the computed score times that divisor at one decimal. It is not the
sum of the subscores listed beside it, and the two differ whenever a domain outside the base is
assessed and the base is below 25: a scan whose three endpoint domains score 20 each and whose
identity domain scores 25 prints `80 ÷ 1 = 80`, although its subscores add up to 85. The HTML/PDF
report's "How this score was computed" sentence says the subscores are summed only when the
numerator really is their sum; otherwise it says they are combined from the anchor and are not
summed, and names the numerator it divides. **A rollup
divisor other than 1.5 is expected and correct** for any scan with partial domain coverage; a full
6-of-6 scan still divides by 1.5. `intelligence-{stamp}.json` carries both figures as
`score.rollup_sum` and `score.computed_score`. A score saved before this rule carries no
`rollup_sum`; rendered again, its rollup line falls back to the subscore sum.

**"N of 6 domains assessed."** The executive summary and scorecard markdown, the HTML report,
the DOCX report, the dashboard executive page, and `intelligence-{stamp}.json` disclose this
coverage sentence next to the headline score. The dashboard's Export PDF (the `/print` page)
shows the headline score without it. It tells you how many of the six domains (§3, §3.5)
had assessable evidence for this scan. If you expect a domain to be missing, check what to scan to
raise coverage: `data_at_rest` needs the database, storage, Kubernetes or vault connector scanners enabled and reachable;
`data_in_motion` needs the email or broker scanners enabled and reachable (see
[`docs/operators-guide.md`](operators-guide.md) for the operator-facing guidance).

**The not-computed state.** If a scan assesses zero of the six domains, QU.I.R.K. does not print a
`0/100` — a `0` would misleadingly read as "posture is bad" when the truth is "we have no evidence
at all." Instead the report shows an explicit statement: *"Readiness score not computed — no domain
had assessable evidence."* Treat a not-computed report as a scan-configuration problem to fix, not
a security finding.

**Score not computed because scoring failed (Phase 278).** The same state also appears when QUIRK could not build or score the evidence on the server. Then `/api/scan/latest` still answers with the findings and certificates, but the score, the rating, the six subscores, the confidence score, the projected score and the score lifts of the roadmap are all empty, never 0 and never POOR, and the reason reads "Score not computed: scoring failed on the server; see the server log." The server log holds the details; the message to the browser never carries exception text. The Executive page, the /print page, the Roadmap, Data at Rest and Healthcare pages show "Not computed" and that reason, with no gauge, no verdict band and no projected score. When only the confidence calculation fails, the score stays and "Confidence not computed" is shown. Treat it as a server problem to fix, not as a finding about the estate.

**Unassessed subscores render as an em-dash, not a zero.** On the dashboard executive page, a
subscore category with no assessable evidence renders as `—` in place of a numeric gauge, in the
same layout slot a real gauge would occupy — a `0` there would misrepresent an untested category as
"tested and terrible."

> **Client Conversation — Coverage & the Not-Computed State:**
> "The score you're looking at is computed only from the parts of your estate we actually got
> evidence for this run — the report tells you exactly how many of the six domains that was. An
> unassessed area doesn't drag your score down or prop it up; it's just excluded until we scan it.
> If a domain shows as not assessed, that's a to-do for widening scan coverage, not a finding about
> your posture in that area."

**Scores are not comparable across scoring versions.** Because the aggregation formula itself
changes — not just the underlying findings — a score computed under one scoring version is not
directly comparable to one computed under another, even for the identical estate. The executive
and scorecard markdown, the HTML and DOCX reports, the dashboard executive page and
`intelligence-{stamp}.json` carry a version marker next to the headline score, currently
`Scoring version: 4.3` (on the dashboard, hovering it shows `scoring v4.3 — not comparable with v4.2 or
earlier scores`), for
exactly this reason; see `CHANGELOG.md`'s 5.25.0 entry for the v3 migration decision record.
The dashboard's Export PDF (`/print`), trend timeline, scan history and Compare page show scores
without the marker. QU.I.R.K. does not rewrite old report files or `intelligence-{stamp}.json`
files to make old and new scores artificially comparable, so compare those only within the same
scoring version. The dashboard keeps no per-scan score: its trend timeline, scan history and
Compare page rescore every past scan from its stored endpoints with the current scoring code and
with that scan's own recorded calibration (see "One scan, one calibration" below), so
an old scan shows a v4.3 score there, so the whole history moves together after an upgrade and a delta between two stored scans stays honest. Only the Executive page shows the version; Compare, Trends, History and /print carry no marker. Saved report files, `intelligence-{stamp}.json` files and
merge-run records keep the version they were written with: a scan from 2026-09-14 whose
intelligence file records `scoring_version: "3.0"` and a score of 15 (computed 61) reads 18
(computed 71) when the dashboard rescored it under 4.0, before the 4.1 changes.

**What moves under scoring v4.** v4 changes how a weakness is weighed (§3: by count, not by share),
not how harsh the scale is. The calibration estates the project uses keep their scores: 100, 78,
46, 24 and 18. Only the largest one's uncapped figure moves, from 71 to 74, and its ceiling holds
it at 18. Estates whose score was propped up by many healthy endpoints score lower, small estates
score somewhat higher (§3, "Small estates"), and an estate with classical ECDSA certificates loses
the old +4 ECDSA credit and takes the −8 classical-key penalty instead (§3.4). For example, the
project's remediated multi-host reference estate moves from 84 to 80. Those are the v3-to-v4 figures. Later,
under scoring version 4.1, neutral entry for a newly assessed domain ("How the assessed
domains combine" above) moved the three middle calibration estates from 78, 46 and 24 to 74, 42
and 19.

**What moves under scoring v4.1.** v4.1 keeps the v4 curve, the weights and the existing ceilings.
It changes two rules for the same evidence: closed ports, hosts that did not answer the liveness
check and other advisory rows no longer count as scan errors, and a newly assessed domain enters the
score neutrally. It also adds one ceiling: an open MEDIUM finding limits the score to 95 (see "An
open MEDIUM finding limits the score to 95" below), which moves only a score that would otherwise
be 96 to 100, so no rating changes because of it. The pristine calibration estate has no open
MEDIUM finding, so it stays at 100. The project's
oqs-nginx lab (an ML-DSA leaf certificate from an untrusted CA plus a hybrid post-quantum key
exchange) moves from 100 to 95. In that release the dashboard marker read `scoring v4.1 — not
comparable with v4.0 or earlier scores`. `CHANGELOG.md` names every other estate whose score moved
in that release and why.

**What moves under scoring v4.2.** v4.2 keeps the v4 curve, the weights and every ceiling. It changes
one rule for the same evidence: REST fuzz results become findings on every surface, and
`tls_downgrade_accepted` (now LOW) and `hsts_missing` (now MEDIUM) leave the fuzz agility count, so
only `alg_confusion` and `cipher_weak` rows count there. Rows written before 4.2 by the three
defective probes (`cipher_weak`, `tls_downgrade_accepted`, `hsts_missing`), and `alg_confusion` rows
written before the control-token check, carry no observation marker and raise no finding. They are not
inventory-only for the score: the agility count reads the stored severity, so such a row stored as
CRITICAL or HIGH still costs agility points. The numbers below were measured on a companion estate
that scored 75 under 4.1 (a TLS 1.3 host with an RSA-2048 certificate that verifies, held at 75 by the
no post-quantum key exchange ceiling). Adding one finding to it:

- A JWT algorithm confusion finding (CRITICAL) moves it from 74 to 30, GOOD to POOR. 34 is the
  CRITICAL ceiling, not the score: the computed score of 88 is compressed onto 0 to 34, which gives 30.
- A weak-cipher finding (HIGH, with the observation marker) moves it from 74 to 61, GOOD to MODERATE.
  69 is the HIGH ceiling, not the score: the same computed 88 compresses onto 0 to 69, which gives 61. A
  scan whose computed score is 100 lands on 69.
- A missing-HSTS finding (now MEDIUM, HTTPS only) moves it from 74 to 75, and a legacy-TLS finding (now
  LOW) from 74 to 75. The 75 cap binds before the MEDIUM ceiling of 95.
- A plaintext-spec finding (`http_creds`, MEDIUM, unchanged) stays at 75; it is now listed as a finding.
- Rows stored before 4.2 for the three defective probes, and `alg_confusion` rows stored before the
  control-token check, stay at 74: they carry no observation marker and raise no finding.
- Several `alg_confusion` rows with the marker on one host and port collapse to one finding: 1 or 3
  rows both give 74 to 30.
- A PQC-hybrid estate with a computed score of 100: the plaintext-spec finding moves it from 100 to 95,
  and a weak-cipher finding from 100 to 69.
- A fuzz finding on the same host and port as the TLS scanner's finding for the same fact merges with it
  into one finding, and the higher severity wins; a different host string stands alone.

Across the 138 families of the project's census, 136 are byte-identical; of the eleven REST fuzz families
only two move: `alg_confusion` from 83 to 34 and the observed `cipher_weak` family from 83 to 68. Those
two are fuzz rows alone with no companion, so the scores sit just under the ceilings. These figures
were measured, not predicted. On the dashboard, hovering the marker shows `scoring v4.2 — not
comparable with v4.1 or earlier scores`, and `CHANGELOG.md` records the same movement.

**What moves under scoring v4.3.** v4.3 keeps the v4 curve, the remaining weights and every ceiling. It changes which stored rows reach a ceiling or a counter, so the same estate can score differently under the same arithmetic. The movement was measured, not predicted: over 171 fixture families, 4 rose, 14 fell, 1 is no longer computed, 18 moved without a change of the headline number and 134 did not move; over 172 estates (the clean companion estate (75) alone, and with each family added), 6 rose, 12 fell, 12 moved without a change of the headline number and 142 did not move. Every change is attributed to one rule.

Falls:

- A weak suite is a finding on broker and mail ports. A broker or mail TLS port whose complete suite check found a weak accepted suite now raises HIGH "Weak cipher suite on broker TLS endpoint" or "Weak cipher suite on email TLS endpoint", also when the suite the server negotiates first is better (see section 5). Suites that already cost points with no finding behind them (NULL, anonymous, export-grade, DES, 3DES, RC4, RC2, IDEA, MD5) are now named by one. That HIGH finding limits the score to 61 on the clean estate: the largest fall is 16 points for a family (84 to 68) and 14 for the estate (75 to 61). No weak-suite row scores higher than before, on any of 564 suite names checked.
- A plaintext server in an OpenAPI spec is a HIGH finding (75 to 61 on the estate) and an operation without authentication is a MEDIUM finding, so a stored spec rescores lower.
- Identity counters read what the findings read. DNSSEC NSEC and DS mismatch now cost one point each in Identity Trust. An S/MIME certificate that was hidden by a serial-number collision becomes visible only after a rescan with fingerprints, and then costs its HIGH: 75 to 61 on the estate.

Rises:

- The two removed agility drivers: +1 point where the row is not at a ceiling.
- A directory without AD CS: 73 to 75 inside an estate.
- A mail port that limits connections: 74 to 75 on all six STARTTLS and implicit mail labels, because it is no longer charged as missing STARTTLS or as plaintext.
- The largest rise is two points, on a clean estate that also holds an OpenAPI or REST fuzz scan error, or an AD CS container that was not found. They are two different reasons. An OpenAPI or REST fuzz scan error goes from 71 to 73 because the same row was charged twice, once as a scan error and once by the removed agility driver, and the second charge is gone; the scan error itself still costs two points (75 without the row). The AD CS container goes from 73 to 75 because it is no longer an error.

A scan that is only a directory with no AD CS container used to read 81 GOOD; it now has no computed score.


**Expect scores to drop under scoring v3, and that is the intended correction.** Every reference
estate the project re-scored dropped (a 31-host estate went from 87 to 18). v3 makes two
changes a client will notice:

- **Consequence is now absolute, not proportional.** Previously every penalty was
  `prevalence × weight`, so five CRITICAL findings counted less in a large estate than in a small
  one. An attacker needs one. A count of open CRITICAL or HIGH findings now sets a **ceiling**
  on the score regardless of how small a fraction of the estate they represent: 1 or more CRITICAL
  caps the score at 34, 5 or more CRITICAL at 25, 3 or more HIGH at 54, and 1 or 2 HIGH at 69 (the
  lowest applicable ceiling wins). Since scoring v4.2 the REST fuzz findings count toward these ceilings
  like any other finding: the CRITICAL JWT algorithm confusion (`alg_confusion`) and the HIGH weak-cipher
  finding (`cipher_weak`) raise the CRITICAL and HIGH ceilings, the MEDIUM HSTS and plaintext-spec
  findings (`hsts_missing`, `http_creds`) raise only the MEDIUM ceiling of 95 (below), and the LOW
  legacy-TLS finding (`tls_downgrade_accepted`) raises no ceiling. Since scoring v4.3 the OpenAPI findings count the same way (the HIGH plaintext-server finding raises the HIGH ceiling, the MEDIUM unauthenticated-operations finding the MEDIUM ceiling), and so does a weak suite on a broker or mail port (HIGH). These ceilings are the one charge for those facts. The ceiling
  *compresses* the score into the permitted range rather than flattening it, so remediation still
  moves the number — a capped estate is not a frozen one.
- **A perfect classical score no longer reaches 100.** An estate with no observed hybrid
  post-quantum key exchange is capped at the top of GOOD (84). On a quantum-readiness assessment, 100
  has to mean quantum-ready; an estate that is immaculate by every classical measure is still
  exactly as exposed to harvest-now-decrypt-later as it was before the engagement began.
  The advisory a scan records when the scanning host's own OpenSSL is too old to test for the
  hybrid key exchange does not lift this ceiling: the scanning host could not test the target, so
  nothing post-quantum was observed, and the ceiling's reason ("no post-quantum key exchange
  observed") stays true. Re-scan from a host with OpenSSL 3.5 or later to get a real answer (§3.4).

**An open MEDIUM finding limits the score to 95 (introduced in scoring v4.1, still in force).** A scan with at least one open
MEDIUM finding cannot score above 95, which is still EXCELLENT (§2). Unlike the CRITICAL and HIGH
ceilings, this one does not compress the range: a score of 95 or below keeps its number, and a
score that would otherwise be 96 to 100 reads 95. Its reason reads *"N open MEDIUM findings —
score limited to 95 (computed C)"*, for example *"1 open MEDIUM finding — score limited to 95
(computed 100)"*. The reason appears only when this ceiling actually lowered the number. When
another ceiling (open CRITICAL or HIGH findings, or no post-quantum key exchange observed) already
holds the score lower, the MEDIUM ceiling changes nothing and that ceiling's reason is the one
shown.

**A capped headline score says so.** Whenever a ceiling binds, the headline score in the executive
summary and scorecard markdown, the HTML and DOCX reports, and the dashboard Executive page,
Executive Verdict and Export PDF carries a reason naming what capped it and disclosing the uncapped
figure — for example *"5 open CRITICAL findings — score limited to 20 (computed 81)"*. The trend
timeline, scan history, Compare page and per-segment gauges show the number without a reason.

**Every dashboard score applies the finding ceilings.** The trend scores (`/api/trends` and
`/api/trends/timeline`), the multi-sensor merge scores (`/api/merge/latest`, including the
per-segment gauges), `quirk sensor merge`'s printed band and the Slack drift notification's band
derive findings the same way the headline score does, so the CRITICAL and HIGH ceilings bind there
too. Merge-run scores recorded before this release were computed without findings and are not
recomputed. A history chart can therefore show a step at the release that introduced this.

**One scan, one calibration.** When a scan runs, it records the calibration it was scored with:
the profile (`intelligence.profile`) and any `intelligence.calibration_overrides` (configuration
guide). Every surface scores that scan with its own recorded calibration: the CLI and HTML/DOCX
reports, the dashboard headline (including an older scan picked in the scan selector), the
roadmap's score-lift badges and Projected Score, scan history, both sides of Compare, the Trends
page and its timeline, and the scheduled-scan notification. So one scan shows one score
everywhere, and changing the calibration later changes new scans only. A scan stored before
this release has no recorded calibration. It is scored with the profile of the dashboard job
that ran it, or balanced when there is none, never with another scan's calibration, and the
Executive page, the scan-history row, the Trends panel, each side of Compare and the Export PDF
say *"Calibration not recorded for this scan; scored as <profile>."*

When the Trends score delta compares two scans scored under different calibrations, the Score
Delta panel and the scheduled-scan Slack and email alerts say *"Scored under different
calibrations (<previous> -> <current>); the score delta is not a like-for-like posture change."*
For its score trigger the scheduled-scan alert re-scores the previous scan under the current
scan's calibration and tests that like-for-like delta, so a calibration change alone does not
alert and a real drop still does. The Slack and email alerts then add *"Like-for-like delta (both
scans under the current calibration): <delta>"*, and the webhook payload carries
`calibration_changed` and `like_for_like_score_delta`. Every channel sets the like-for-like delta
only across a calibration change; otherwise the webhook sends `null` for it.

**Why a scheduled scan failed (Schedules page, Phase 260).** On the Schedules page, a schedule
whose latest run failed shows a `failed` status badge. When the scheduler recorded a reason, the
badge shows it in a tooltip on hover and when the badge has focus (Tab to it; screen readers announce *"Last run
failed: <reason>"*). The reason reads `<label>: <detail>`, for example
`scan-config-unreadable: <error>` or `scan-exit-2`; the label says which step failed (the
Operator's Guide §21 lists them) and the detail is the error text after credential scrubbing,
at most 500 characters. The reason is shown as plain text. A completed latest run shows no
reason, even if an earlier run failed.

The merged (multi-sensor) view is scored as one estate with one calibration: the console's
calibration as configured when the merge ran (`quirk sensor merge` or the automatic merge), which
is recorded with the merge and used for the overall score, every per-segment gauge and every
dashboard view of pushed sensor rows: the headline with or without a selected segment, their
scan-history row, Trends and Compare (a past session uses the merge that covers its scan, as
described below). That includes a latest headline whose five-minute window
also holds rows of a local scan that ran just before the push: the set includes sensor rows, so it
is a merged view. Rows from local scans only keep each scan's own calibration,
even when a segment is selected. A merge recorded before this release is scored balanced and
carries the same not-recorded sentence. Sensors' own profiles are not used, because one score
over a union scored under several profiles would mean nothing. There is no merged-view
notification.

**Sensor sessions use the merge in force at their scan (Phase 264).** A past sensor session in
History, Compare, Trends or the headline is scored with the calibration of the first merge whose
time is at or after that session's last scan, not with the newest merge. A session pushed after
the newest merge shows "Calibration not recorded for this scan; scored as balanced." until a merge
covers it. When that merge runs, the session's number moves once, to that merge's calibration, and
the note disappears. This state is common: the automatic merge waits for all sensors by default,
and air-gap imports never merge on their own. The merged view itself keeps using the newest merge.
On the latest headline, a five-minute window that holds several pushes takes its time from the
newest sensor row in it. History, Compare, Trends and the headline give one number for one session.
Scores of past sensor sessions can therefore differ from earlier releases when their covering
merge recorded a different calibration from the newest one; the scoring formula did not change.

> **Client Conversation — Why the score dropped after an upgrade:**
> "Your infrastructure didn't get worse and we didn't start grading harder for its own sake. The
> old formula measured what *proportion* of your estate was affected, which meant a serious problem
> could be diluted by everything around it that happened to be fine. It now measures consequence
> directly, because an attacker only needs the one. Where a cap applies, the report tells you which
> finding set it and what the number would otherwise have been — and clearing that finding set
> lifts the cap."

The dilution in that box is consequence dilution: a serious finding being averaged away by the
healthy part of the same estate. The finding ceilings address it. A different kind, scan-depth
dilution, was resolved by scoring v4 (Phase 234). Under v3, holding every weakness fixed, observing
more healthy endpoints (a deeper or wider scan of the same estate) could raise the readiness score,
because the endpoint and certificate counts that most ratio terms divided by grew with the scan,
and a single newly observed ECDSA certificate also lifted the agility subscore. Under v4 each
weakness is weighed by its own count (§3), scan errors are counted the same way, and the ECDSA
credit is gone (§3.4), so adding only healthy endpoints in domains that are already assessed no
longer raises the score. A domain assessed for the first time no longer raises it either (§3,
"Newly assessed domains", and "How the assessed domains combine" above). The before-and-after measurement, rung by rung, is recorded in
`.planning/decisions/234-p2b-fix-and-ladder-remeasurement.md`.

**Gauge colors now agree with the report band (SCORE-07).** The dashboard's subscore gauges (the
0–25 gauges on the Executive page, including Data at Rest and Data in Motion) used to derive their
green/amber/red boundaries independently of the report's EXCELLENT/GOOD/MODERATE/FAIR/POOR band
table in §2. As of Phase 188, both read from the same single source (`quirk/severity_bands.py`),
so the gauge color and the report band can never silently disagree. The gauge converts a subscore
to a percentage of its maximum and applies the band thresholds to that percentage. This moved the
gauges' visible color boundaries: green now begins at 70% (previously 80%), amber covers 35–69%
(previously roughly 50–79%), and red begins below 35% (previously below 50%) — the gauge did not
get more lenient, it got *correct*, now matching the GOOD/FAIR boundaries in §2's table exactly.
The large Overall Readiness gauge is not band-colored: it is always drawn in the dashboard's accent
colour, and its band is shown by the Executive Verdict panel above it (§19.5).

**The honest-absence convention now extends to per-segment gauges, the trend timeline, and scan
history (Phase 199, TRIAGE-10).** The em-dash-not-zero rule described above for the six subscores
applies identically to three more surfaces: the executive dashboard's per-segment gauges row, the
trend timeline's per-session points, and the scan-history list's per-scan score column. A
per-segment gauge, timeline point, or scan-history score showing `—` means that segment or session
was not assessed, and it must never be read as a score of `0` or as worst-case risk. For a
per-segment gauge this includes a segment whose scoring raised an exception (logged as a warning).
On the scan-history list a session whose scoring raised an exception stays in the list with
a neutral "Score unavailable" badge and `—` in its three count cells, never `0`; the server log
records the reason. On the trend timeline that session's point is left out, and a line under the
chart says "{N} session(s) could not be scored and are not plotted." The other sessions on both
surfaces keep their normal scores. A Compare that includes the failed session still fails for that
request. Because scoring failures on one segment now surface as
unassessed rather than a fabricated `0`, a single gauges row can legitimately show a mix of scored
and unassessed segments side by side.

Readiness scores are also now float-capable in transport, even though scoring itself still only
ever emits whole numbers today: the `/api/merge/latest`, `/api/trends`, `/api/trends/timeline`, and
`/api/scans` JSON responses may serialize a score with a decimal point (for example `71.0` rather
than `71`). Anything that consumes these endpoints programmatically should parse score fields as
numbers, not as integers, rather than assuming an integer-shaped response body.

---

## 4. Severity Tiers

Every finding in a QU.I.R.K. report is assigned one of five severity levels. CRITICAL and HIGH indicate active risk that should be addressed immediately or within 30 days, independent of any quantum threat. MEDIUM and LOW require a remediation schedule. INFO items are planning advisories.

| Severity | Color (HTML/PDF report) | What It Means | Recommended Response |
|----------|-------|---------------|---------------------|
| CRITICAL | Red | Cryptographic failure with no mitigation — e.g., an expired TLS certificate, an undersized SAML signing key (RSA below 2048 bits), a REST API that accepts a forged token, a bearer token whose JWT is unsigned (`alg:none` or no `alg`) | Immediate remediation — stop using this in production |
| HIGH | Orange | Active risk with known exploit path — e.g., plaintext HTTP, HTTP on TLS port | Remediate within 30 days |
| MEDIUM | Yellow | Risk that degrades posture but no immediate exploit — e.g., TLS handshake blocked assessment, unknown services | Investigate and validate within 90 days |
| LOW | Blue | Technical debt or deprecated standard — e.g., legacy TLS 1.0/1.1 allowed | Schedule upgrade — typically 1–2 sprint cycles |
| INFO | Gray | Observations and planning advisories — e.g., quantum migration advisories, mTLS signals | Awareness — no immediate action required |

**Badge colours are unchanged; the HIGH badge text got darker for legibility (Phase 165, A11Y-03,
released in 5.18.0).** The severity colour coding above still means exactly what it always meant —
HIGH is still the same orange, CRITICAL is still the same red. What changed is the *text drawn on
top* of the orange HIGH badge on the dashboard's Findings page: it now renders in a dark foreground
instead of white, closing a WCAG 2.1 AA contrast gap (2.85:1 white-on-orange, now 5.97:1
dark-on-orange). The red CRITICAL badge keeps white text, which
already clears AA (4.80:1 in the dark theme). Do not read any change in what a colour signifies from
this — only legibility moved.

> **Client Conversation — Severity Tiers:**
> "We use five severity levels. CRITICAL and HIGH are things we'd want fixed in the next 30 days — they're risks you have right now, today, independent of any quantum threat. MEDIUM and LOW are things that need a remediation schedule. INFO items are planning advisories — they tell you what to think about for the quantum migration, but there's no immediate action required."

---

## 5. Common Finding Types

The table below maps common finding titles to their plain-English explanation and the recommended client action.

| Finding | Severity | Plain-English Explanation | Client Action |
|---------|----------|--------------------------|---------------|
| Plaintext HTTP service detected | HIGH | Service responding over HTTP with no TLS | Enable TLS, redirect HTTP → HTTPS |
| HTTP on TLS-designated port | HIGH | HTTP found on a port expected to serve TLS (by default 443, 4433, 5001, 8443, 9443 or 10443, plus any `scan.tls_designated_ports` you configure) | Check service config — likely misconfigured |
| Only legacy TLS versions offered (no TLS 1.2+) | HIGH | The highest TLS version the endpoint offers is TLS 1.1 or older, including servers that offer only SSLv2 or SSLv3; no modern protocol is available to negotiate | Enable TLS 1.2 or 1.3 and retire the legacy protocols |
| Legacy TLS versions allowed (TLS 1.0/1.1) | LOW | Server offers TLS 1.0/1.1 alongside TLS 1.2+; on the dashboard the same finding is titled "Legacy TLS versions offered alongside TLS 1.2+" | Disable TLS 1.0/1.1 in server config |
| Weak TLS cipher suites accepted | HIGH | The endpoint accepts RC4, 3DES, NULL, EXPORT or MD5 cipher suites, or SSLv2/SSLv3 (the dashboard titles it "Weak cipher suites enabled") | Remove the weak suites from the server cipher list |
| JWT algorithm confusion: server accepted a forged HS256 token | CRITICAL | (REST fuzz, `--fuzz-jwt-alg-confusion`) The API accepted a token QUIRK re-signed with HS256 using the server's published verification key as the shared secret, so anyone who can read that key can mint accepted tokens. It is reported only when the same path refused a control token with a bad signature (401 or 403), so a public endpoint that ignores the token is not reported | Pin the accepted algorithm per key on the server and reject HS256 wherever an asymmetric key verifies the token |
| HSTS header missing on HTTPS API | MEDIUM | (REST fuzz) No successful (2xx or 3xx) HTTPS response in the run carried a Strict-Transport-Security header. Error responses are not judged, and a missing header over plain HTTP is not reported | Send Strict-Transport-Security with a max-age of at least 31536000 on every HTTPS response |
| Spec sends authenticated requests to a plaintext HTTP server (declared in the spec, not tested) | MEDIUM | (REST fuzz) The OpenAPI spec declares an `http://` server and declared authentication. Read from the spec, never tested against the server | Change the spec's servers to `https://` and serve the API only over TLS |
| API spec declares a plaintext HTTP server | HIGH | (Phase 278) The OpenAPI or Swagger 2 spec you gave the scan lists an `http://` server, so a client that follows the spec sends its requests and the answers without encryption. The text reads "The API specification lists a plain-HTTP server at *host*:*port*, so a client that follows it sends its requests and the answers without encryption, where anyone on the network path can read or change them." and always ends "This was read from the spec; it was not tested against the server." One finding per host and port. The port is the one the server entry declares, or 80 when it declares none. When the spec also declares authentication the text adds that credentials sent to this server would travel unencrypted, and a REST fuzz `http_creds` finding for the same scan is not shown beside it. An `http` server entry that names no usable host (for example `http://`, or a host given by a variable with no usable default) still raises one finding, with host `unknown` and the text "one or more plain-HTTP servers that do not name a usable host". A server on `localhost`, a `*.localhost` name, 127.0.0.0/8 or `::1` is a development entry: an INFO row, no finding, no points. A private address such as 10.0.0.5 is not. Swagger 2 specs count when `schemes` contains `http` and `host` is given. It never closes by itself (see "OpenAPI findings never close" below) | Serve the API over HTTPS only: change the server entry in the spec to the HTTPS scheme, and redirect or close the plaintext HTTP port |
| API operations without authentication | MEDIUM | (Phase 278) The spec declares no security requirement for one or more operations. One finding per API (host and port), with the number of operations and up to 20 `METHOD path` entries; "N more are not listed" says how many were left out. Read from the spec and not tested against the server, so it says nothing about what the server really enforces. It is also raised for a spec whose only server is loopback, because the operations are unauthenticated whatever the server. It never closes by itself | Confirm that each listed operation is meant to be public. For the others, declare a security requirement in the spec and enforce it on the server |
| TLS certificate expired | CRITICAL | Certificate past its `Not After` date | Renew certificate immediately |
| TLS certificate is self-signed | HIGH | Certificate not issued by a trusted CA | Replace with CA-issued cert |
| TLS certificate issued by untrusted CA | MEDIUM | Certificate chain does not validate to a trusted root | Replace with a cert from a trusted CA, or install the correct chain |
| TLS certificate uses a weak signature hash | HIGH / LOW | (5.29) The server's leaf certificate is signed with SHA-1, MD5, MD4 or MD2, hashes with practical collision attacks. HIGH for a CA-issued leaf; LOW for a self-signed leaf, which already carries the HIGH "TLS certificate is self-signed". Only the leaf is checked: intermediate certificates are not stored | Reissue the certificate with a SHA-256 or stronger signature |
| TLS handshake blocked assessment | MEDIUM | The TLS handshake failed or timed out, so the negotiated version, cipher suite and certificate could not be assessed. An HTTP service that answered on the same TLS port is folded into this one finding, whatever order the two rows were stored in | Validate service config; add to exclusions if expected |
| TLS capability enumeration incomplete | MEDIUM | The TLS handshake completed and the negotiated version was recorded, but a later step failed: listing the supported versions and cipher suites, or (when the certificate could not be parsed) recording the certificate itself. The error detail says which. The endpoint keeps the findings that were observed (legacy TLS, expired or self-signed certificate, weak key) and gains this finding, because weaker protocols or suites the server also offers may be missing. An endpoint whose handshake itself failed still gets only "TLS handshake blocked assessment" | Re-scan the endpoint and check that it answers repeated connections and non-default protocol offers |
| TLS certificate uses quantum-vulnerable {alg} key | MEDIUM | The leaf certificate key is RSA (including RSA-PSS, see "RSA-PSS keys" below), ECDSA or EdDSA (Ed25519, Ed448), all broken by a large quantum computer. The title names the key algorithm (for example "TLS certificate uses quantum-vulnerable RSA key"; an RSA-PSS key keeps the "RSA" title and says RSA-PSS in the description). One finding per certificate key; an ECDSA key under 256 bits is HIGH under its own "undersized ECDSA key" title instead. An ECDSA or RSA key whose size was not recorded (stored as 0) is not undersized and keeps this MEDIUM. The dashboard's older "Quantum-vulnerable algorithm: ..." title is retired and no longer appears | Plan migration to a post-quantum or hybrid certificate when your CA offers one |
| Kerberos weak etype: *name* | CRITICAL / HIGH | The KDC accepts a weak Kerberos encryption type: DES etypes are CRITICAL, RC4-HMAC is HIGH. AES-128 and AES-256 are not weak and raise no finding. One finding per host, port and etype, on both the report and the dashboard | Disable RC4-HMAC and DES etypes in the KDC configuration; enforce AES-256 as the minimum |
| DNSSEC: *condition* | CRITICAL / HIGH / MEDIUM | One finding per zone condition, on both surfaces. CRITICAL for a signing algorithm that is broken (RSASHA1, RSASHA1 with NSEC3, RSAMD5, DSA); HIGH for an unsigned zone ("DNSSEC: NONE"), a SHA-1 DS digest or a DS record that matches no DNSKEY. DS records are read from the parent zone's nameservers, never from the zone itself, and the chain is judged for each nameserver on its own: when only some nameservers fail, the finding names them. A SHA-1 DS digest is reported even beside a SHA-256 DS. An unsigned zone gets no DS check. The scanner compares key tags only: it does not validate signatures or the chain up to the root. A zone is unsigned only when its authoritative nameserver answers the DNSKEY query with NOERROR and no DNSKEY record. That answer must also carry the authoritative-answer (AA) flag, with or without `connectors.dnssec_resolver`: a configured resolver only locates the zone's nameservers, and the DNSKEY query still goes to them. The one exception is a zone that has NS records but none of whose nameserver names resolves to an address: the scanner then asks the configured resolver itself and trusts its answer without AA. A name with no NS records (for example `www.example.com`) is not a zone: it gives no row. Every distinct nameserver address of the zone is asked, so the result does not depend on nameserver order: if any authoritative answer carries a DNSKEY the zone is signed, and it is unsigned only when every authoritative answer lacks one. A SERVFAIL, REFUSED or NXDOMAIN reply, a NOERROR reply without AA (a referral or lame server), or no answer is not an authoritative answer; only when none answers authoritatively is the zone a target that did not answer, not an unsigned zone: it gives no DNSSEC finding. When another zone answered, the failing zone gets an error row (an INFO "Informational protocol observation" that counts as one scan error and can lower confidence); when no zone answered, the connector is skipped (§22); MEDIUM for NSEC records, which let a client walk the zone. A key-signing and a zone-signing key on the same algorithm give one finding, not two. The advice for a weak algorithm follows RFC 8624 (migrate to algorithm 13 or 15) and notes that both are still quantum-vulnerable | Re-sign the zone with a current algorithm; track DNSSEC post-quantum work |
| Plaintext Kafka listener detected | HIGH | A broker port answered a Kafka ApiVersions request without TLS, so topic data and SASL credentials cross the network unencrypted. The port must send back a Kafka reply: a port that only accepts the connection, or that answers as Redis, AMQP or TLS, is not reported. A Kafka broker older than 0.10 has no ApiVersions request and is not detected | Disable the PLAINTEXT listener or restrict access to it; require SSL or SASL_SSL |
| Plaintext AMQP listener detected | HIGH | A broker port answered the AMQP protocol header with an AMQP reply (a Connection.Start frame, or the AMQP header a broker sends back when it does not support the requested version) without TLS. A port that sends a TLS alert, a Redis or Kafka reply, an exact copy of the probe's own header (an echo service), or nothing is not reported | Disable plaintext AMQP; require AMQPS for every client |
| Plaintext Redis listener (no auth) | HIGH | A port answered a Redis PING with `+PONG` without TLS: the server asks for no password. Since Phase 265 the port-fingerprint stage also sends this PING, so plaintext Redis is found on any scanned port, not only on the broker scanner's default ports; it used to read MEDIUM "TLS handshake blocked assessment" or "Unknown open service" there. One row per host and port. A POP3 `+OK` greeting, a `-ERR` line or an array reply is not Redis | Enable TLS and require AUTH; bind the plaintext port to localhost only, or disable it |
| Plaintext Redis listener | HIGH | (Phase 277) A port answered a Redis PING without TLS, but not with `+PONG`. `-NOAUTH`: the server asks for a password, but the password and every command and value after it cross the network in clear text. `-DENIED`: protected mode refused this remote client, yet the listener is reachable in plaintext. A row stored before the reply was recorded reads the same title and says the reply is not known, so whether a password is asked for is not known; rescan to record it. Same severity, same remediation and same identity as the "(no auth)" title, so closure, tickets, Trends and Compare never show the change of title as a change. `-NOPERM` is not read as Redis | Enable TLS and require clients to use it; bind the plaintext port to localhost only, or disable it. For `-DENIED`, do not switch protected mode off to allow remote plaintext access |
| Weak cipher suite on broker TLS endpoint | HIGH | A Kafka, RabbitMQ (AMQPS) or Redis TLS port accepts at least one weak suite. QUIRK runs a complete suite check on the port (TLS 1.0 to 1.3) and raises the finding when it found a weak suite, **also when the suite the server negotiates first is better** (for example TLS 1.3 with the weak TLS 1.2 suites left in place), and also when the row stores no TLS version. The description names the weak suites and says what is true for them: "no encryption" (NULL), "no server authentication" (anonymous), "export-grade, broken cipher or hash" (export, DES, 3DES, RC4, RC2, IDEA, MD5), "RSA key exchange (no forward secrecy)", or "static key exchange (no forward secrecy)". It never calls an ECDHE or DHE suite non-forward-secret, and ECDHE or DHE with AES-CBC is not flagged. When a stronger suite is also offered it says "A stronger suite is also offered, but the weak ones remain available to any client that proposes them." One finding per host and port. The port's type comes from the broker's own greeting; when none was answered the description adds "The type of broker on this port could not be confirmed: it answered none of the Kafka, AMQP or Redis greetings, so the protocol label is a best guess." It closes only after a complete rescan of that port found no weak suite (the operators guide, "When Weak cipher suite on broker TLS endpoint closes") | Disable the weak suites named above; offer only TLS 1.2 with ECDHE and AES-GCM or CHACHA20-POLY1305, and TLS 1.3. Where RSA or static key exchange is named, plan the key exchange migration to ML-KEM (FIPS 203) |
| Broker scanner did not probe some target hosts | INFO | (Phase 277) Some target hosts had no open port among the scanned ports, so the broker scanner did not contact them. The finding names up to ten hosts. Those hosts were not probed; it does not mean they are clean or run no broker. It is a coverage notice and does not move the score or confidence. The scan can also end before the broker check because no host had an open port, or be a resumed scan with no open-port record; the text says which | Name any host that should be checked for message brokers in connectors.broker_targets (host, or host:port for a non-default port), then re-scan |
| Mail service does not offer STARTTLS | HIGH | (Phase 265) A mail server answered on port 25, 587, 143 or 110 but did not offer STARTTLS. On port 25, mail between servers travels in cleartext. On 587, 143 and 110, user credentials and message content travel in cleartext. A server that offers STARTTLS and then fails the upgrade is a scan error instead, and an unreachable mail port raises nothing | Port 25: enable STARTTLS and publish MTA-STS or DANE so sending servers require it. Other ports: enable STARTTLS and require it, or move clients to the implicit-TLS port (465, 993 or 995) |
| STARTTLS downgrade risk on SMTP | MEDIUM | Port 25 negotiated TLS through STARTTLS, which an active attacker can strip. On the dashboard Data in Motion tab it reads "SMTP STARTTLS susceptible to stripping (port 25)". Raised only when TLS was actually negotiated | Enforce MTA-STS (RFC 8461) or DANE (RFC 7672) so sending servers cannot be stripped to plaintext |
| Weak cipher suite on email TLS endpoint | HIGH | (Phase 278) A mail port (SMTP 25, 465, 587, IMAP 143, 993, POP3 110, 995) accepts at least one weak suite. The same rule, the same kinds of weak suite and the same description as the broker finding above; the text says "server", never "broker". Raised also when the stored suite is better, and also for a server that speaks only TLS 1.0 or 1.1. It closes only when a later scan's complete check of the same port reads `clean`: an unfinished check (verdict empty) and a still-weak server both leave it open, and it is closed per port | Disable the weak suites named above; offer only TLS 1.2 with ECDHE and AES-GCM or CHACHA20-POLY1305, and TLS 1.3 |
| Non-PFS cipher suite on email TLS endpoint | MEDIUM | A mail port negotiated an ECDHE suite below TLS 1.3. ECDHE gives forward secrecy but stays quantum-vulnerable. It is no longer raised for a suite that the HIGH finding names (a NULL or anonymous suite is HIGH only). It is not a closure row: no later scan marks it closed | Prefer TLS 1.3 AEAD suites and plan migration to ML-KEM (FIPS 203) |
| Email scanner did not probe some target hosts | INFO | (Phase 265) Some target hosts had no scanned port that answered, so the email scanner had no evidence they are live and did not probe them for mail. The finding names up to ten hosts. Those hosts were not probed; it does not mean they are clean or run no mail service. It is a coverage notice and does not move the score or confidence | Add the mail ports (25, 465, 587, 143, 993, 110, 995) to `scan.ports_tls` for any host that should be checked for mail, then re-scan |
| S/MIME certificate uses a weak signature hash | HIGH | An S/MIME certificate published in the directory is signed with SHA-1 or MD5. The finding names the certificate holder's distinguished name (sanitised). The scanner reads the directory and no mail | Reissue the certificate from a CA that signs with SHA-256 or stronger |
| S/MIME certificate uses undersized RSA key | HIGH | An S/MIME certificate has an RSA key below 2048 bits | Reissue with an RSA key of at least 2048 bits and revoke the old certificate |
| S/MIME certificate expired | MEDIUM | An S/MIME certificate published in the directory is past its end date | Renew it or remove it from the directory |
| AD CS CA certificate uses a weak signature hash | HIGH | The certification authority's own certificate is signed with a weak hash | Reissue the CA certificate with SHA-256 or stronger |
| AD CS CA certificate uses undersized RSA key | HIGH | The certification authority's certificate has an RSA key below 2048 bits | Reissue the CA certificate with a stronger key |
| AD CS certificate template allows ESC1 / ESC2 / ESC3 escalation | HIGH | A certificate template lets an enrollee supply the subject (ESC1), allows any purpose (ESC2) or carries the certificate request agent EKU (ESC3) | Tighten the template and its enrollment permissions |
| AD CS certificate template carries the Subordinate CA EKU | MEDIUM | A partial LDAP-observable signal for ESC6, not ESC6 itself: ESC6 is a CA-level flag LDAP cannot read. AD CS rows stored from older scans as HIGH for this condition now read MEDIUM | Review the template; verify the CA's EDITF_ATTRIBUTESUBJECTALTNAME2 flag directly |
| AD CS escalation checks not observable over LDAP | INFO | The escalation classes (ESC4, ESC5, ESC7, ESC8) that LDAP cannot show were not checked. Raised once per host and port. It is a coverage gap and counts in the Identity score, except for a directory that reported no AD CS container: that target is not assessed and its gap rows cost nothing | Assess the CA and templates with a tool that can read the CA's RPC, web-enrollment and registry settings |
| AD CS checks not completed | INFO | One or more AD CS checks on this host and port gave no result, so QUIRK could not assess part of the AD CS configuration. The description names what was lost: all AD CS checks (the bind failed or no configuration naming context was found), the search for CAs or for templates (an error, or an LDAP result other than success; entries returned before it stopped are still assessed and the checks "may be incomplete"; a search that stopped before any entry says the checks were not run), one CA whose certificate is missing or unreadable (the CA is named), or checks lost because the directory schema lacks attributes they read (the attributes and the checks, such as ESC1, are named). **No finding for the lost part is not a clean result.** The row counts as one scan error, unlike the email notice, so it lowers confidence. When the directory reports "no such object" for the CA or template container, the text says AD CS may not be installed there, the scan account may not be allowed to see it, or the search base may be wrong, that QUIRK cannot tell which, and that this is neither a scan failure nor a clean result. It still counts as a scan error, because the checks asked for produced no result. Two different lost areas on one host are two findings. Older scans stored these rows too; they now read with this title instead of "Informational protocol observation" | Restore the lost check as the description says (the account's read access, the schema, the CA's published certificate) and re-scan. If AD CS is not used on that directory, remove the target. If it is, check that the target belongs to the forest where AD CS is installed and that the account can read `CN=Public Key Services` (`adcs_search_base` applies only when the directory publishes none) |
| DNSSEC checks not completed | INFO | The DS check, the NSEC check or both gave no result for this zone: the parent zone's nameservers gave no authoritative DS answer, or the NSEC query timed out, errored or came back non-authoritative. The DNSKEY check can also be incomplete: some of the zone's nameservers were not heard (silent, SERVFAIL, non-authoritative, unusable keys, never asked, or the address of the name could not be looked up) or a DNSKEY record could not be read, and the description names them, because a weak key, a broken DS chain or signing served only by them was not examined; this applies to signed and unsigned zones. The description names the check that was lost. **No DS, NSEC or DNSSEC finding for the zone is not a clean result.** The row counts as one scan error, unlike the email notice, so it lowers confidence, and it keeps this scan from marking earlier findings for the zone as resolved. A zone none of whose nameservers answered at all still reads "Informational protocol observation" and is not a clean result either | Follow the recommendation, which names the cause (a nameserver, the scanner's DNS resolver, an unreadable DNSKEY record, or the scan's time budget), and re-scan; check that the scanning host can reach the parent zone's nameservers (or the `dnssec_resolver` port) |
| SSH quantum planning advisory | INFO | Raised for an SSH endpoint whose probe recorded no error (an SSH probe that errored gets an INFO "Informational protocol observation" instead) when the key exchange it offers is classical only. It is based on the key exchange, not the host key. When ssh-audit is installed, the advisory names the classical key exchange methods offered; a server that also offers a hybrid post-quantum key exchange (`mlkem768x25519-sha256`, `sntrup761x25519-sha512@openssh.com` or `x25519mlkem768`, or one of the other hybrid names in ssh-audit's algorithm database: the `mlkem768nistp256-sha256` and `mlkem1024nistp384-sha384` ML-KEM drafts and the round-3 Kyber draft names) gets no advisory. When ssh-audit is not installed the key exchange is not observed, and the advisory says so. When ssh-audit ran but stored no usable key exchange list, the advisory says that instead. Every classical key exchange in ssh-audit's algorithm database (the Diffie-Hellman groups and group exchange, `curve448-sha512`, and the brainpool and other ECDH curves) is rated classical, so a stock OpenSSH server without a hybrid key exchange reads "offers only classical key exchange". A method in neither list is never called classical: the advisory names it and says it was not recognised as post-quantum | Enable the hybrid post-quantum key exchange `mlkem768x25519-sha256` (ML-KEM, FIPS 203). OpenSSH has offered it since 9.9 and uses it by default since 10.0. Keep classical host keys until post-quantum host keys are supported |
| Unknown open service | MEDIUM | Open port did not respond to TLS, HTTP, or SSH probes | Inventory this service; close if unneeded |
| mTLS required | INFO | Service requires client certificate — positive signal. Raised when the handshake itself is refused, and (5.29) when the handshake completes and the server then rejects the connection because no client certificate was sent; in that case the endpoint's certificate findings are kept. Shown on the dashboard Findings page too (5.29). An HTTP service that answered on the same TLS port is folded into this one finding, whatever order the two rows were stored in | No action; note for zero-trust posture documentation |
| JWKS fetched with TLS certificate verification disabled | HIGH | A JWKS URL was fetched with `allow_insecure_jwks` on, so its TLS certificate check was turned off. One finding per URL fetched | Turn off `security.allow_insecure_jwks` (or `--allow-insecure-jwks`) and fix the endpoint certificate. Counted in the findings totals, but does not change the readiness score |
| JWKS key declares alg:none | CRITICAL | (5.29) A key in the target's published JWKS declares `alg: none` (any case). A verifier that honours it accepts tokens with no signature | Remove the alg:none key from the published key set and reject unsigned tokens at every verifier |
| JWKS publishes secret key material | CRITICAL | (5.29) A key in the target's published JWKS carries private or symmetric key members (for example `k` on an `oct` key, or `d` on an RSA or EC key). Anyone who fetches the key set can sign valid tokens | Remove private and symmetric members from the published key set and rotate the exposed key |
| JWKS key uses a symmetric (HMAC) algorithm | HIGH | (5.29) A key in the published JWKS uses an HMAC algorithm (`HS256` and similar) or is an `oct` key without key material. Every party that can verify these tokens can also sign them | Sign tokens with an asymmetric algorithm (ES256 or EdDSA) and publish only the public key |
| JWKS key uses undersized RSA key | HIGH | (5.29) A key in the published JWKS is an RSA key below 2048 bits | Replace the key with RSA-2048 or larger, or move token signing to ECDSA (ES256) or EdDSA |
| Bearer token is unsigned (alg:none) | CRITICAL | The JWT supplied with `--auth-bearer` declares `alg: none` (any case) or carries no `alg`, so it carries no signature a server could verify. Ordinary CRITICAL for scoring: it caps the rating at the top of POOR through the consequence ceiling, like any open CRITICAL | Do not use unsigned tokens; make the issuer sign with a real algorithm and have the API reject `none` |
| Code-signing certificate uses weak algorithm: *subject* | HIGH | Code-signing certificate uses a weak key or hash: RSA < 2048-bit, EC < 256-bit, or a weak signature hash such as SHA-1 or MD5 | Replace the signing certificate with RSA ≥ 2048-bit / SHA-256 or an ECDSA P-256+ key; re-sign artifacts with the new cert |

S/MIME and AD CS findings name the directory object they concern. For S/MIME that is the certificate holder's distinguished name (sanitised), which can include a user's name or mail address, so it appears in the HTML, DOCX, PDF and technical-markdown deliverables you hand to a client. The scanner reads the directory's certificates and never reads mail. Review those reports before sharing them outside the engagement.

Some findings are configuration advisories, such as the JWKS row above. They are listed and counted in the findings totals but are excluded from the readiness score, so they never move the score or its ceilings.

---

### 5.1 OpenAPI findings never close by themselves (Phase 278)

The two OpenAPI findings are statements about a document, not observations of a port. After you fix the spec, a later scan does not close them, and a scan that no longer holds the spec does not close them either. QUIRK keeps no record of which spec a scan read, so it cannot tell "this spec is fixed" from "no spec this time" or "a different spec". Closing on either would report as fixed something nobody checked. After a fix: scan again with the corrected spec, confirm that the finding is gone from the new report, and close the ticket by hand. Also, a spec row never changes the closure of a real finding: an HTTP finding on the same host and port closes exactly as it would without the spec, and the OpenAPI finding at that port stays open.

A spec that names the same server in several scans (or several pushed payloads) is listed once per host and port in a merged view, and the text says how many scans declare it. For the unauthenticated-operations finding the merged view shows the largest count and that scan's operations. Rows stored by earlier releases are read by the same rules: a host stored as `user:pw@host:8080` is shown without the user information, and nothing stored is rewritten.

### 5.2 Weak suites on broker and mail ports (Phase 278)

Both weak-suite findings are raised from one check of the whole port, not from the one suite a row stores. The check asks the server for every suite of TLS 1.0, 1.1, 1.2 and 1.3 and stores a verdict with the row:

| Verdict | Meaning | Effect |
|---------|---------|--------|
| `weak` | A weak suite is accepted. The names are stored with the row, at most a bounded list, and the finding names them | HIGH finding; never closes |
| `clean` | Every command finished, at least one suite was accepted and none is weak | Can close an earlier finding |
| empty | The check was stopped, partial or refused. Nothing is known about the suites | The row's own stored suite is judged as before; no finding is closed |

A suite counts as weak when it has no encryption (NULL), no server authentication (anonymous), export-grade or broken ciphers (DES, 3DES, RC4, RC2, IDEA), a broken hash (MD5), or RSA or static key exchange, which gives no forward secrecy. ECDHE and DHE with AES-CBC are not flagged. Suites that OpenSSL names in its own style (for example `AES128-GCM-SHA256`, `ADH-CAMELLIA256-SHA`) are matched by the same rules only when the scanner could store their RFC-style name; a server that offers only such names can still pass unflagged (ledger row 261228-weak-suite-openssl-style-names-unflagged).

A server that resets or closes the connection when QUIRK offers a switched-off TLS version is not read as having refused the suite. A reset or close counts only when it happens twice, each time followed by a control handshake that the server accepts; a timeout never counts, and a server that cannot be confirmed leaves the verdict empty. A scan error therefore never turns into `clean`.

### 5.3 Mail ports that limit connections, and ports no worker was free for (Phase 278)

A mail server may throttle or ban a client that opens many connections, and a suite check opens many. When a mail port accepts the connection and then answers no TLS probe, the row is **not an observation**:

- `sslyze_fallback = not_conclusive` says the primary check connected but no TLS 1.2 or 1.3 command finished and nothing was accepted. The built-in check ran instead; the row carries no verdict.
- If the built-in check is refused too (an SMTP 4xx greeting, an IMAP BYE, a POP3 -ERR, or a close before the greeting), the row carries `tls_blocker_reason = NOT_ANSWERED`.
- `sslyze_fallback = no_sslyze_slot` says that no sslyze worker was free for that port because other hosts that stalled were holding them. One host can hold at most three. The port was scanned by the built-in check only and has no suite verdict.
- `tls_blocker_reason = NOT_ASSESSED` says no worker was free even for the built-in check, so the port was never contacted. Nothing is known about the server.

Such a row is never charged as "STARTTLS missing" or as plaintext, raises no finding and never closes a finding. When a port was held back, the scan prints one warning that names the count and the ports; rescan them. A server that conclusively speaks only TLS 1.0 or 1.1 is not such a row: it is scored and, with a weak suite, raises the finding. A refusal in the middle of the dialogue, or a 4xx after EHLO, is still a scan error and still costs points.

A mail port you list in `scan.ports_tls` beside the TLS scanner's row: on a STARTTLS port (25, 587, 143, 110) the TLS scanner records an "unknown, not TLS" row, which is the expected answer there. It does not stop an email finding closing, as long as the email scan itself rechecked the port with a verdict `clean`.

---

## 6. CBOM Quantum Safety Labels

The Cryptographic Bill of Materials (CBOM) is an inventory of the cryptographic algorithms the scan recorded in use in your environment. For a TLS endpoint that is the negotiated cipher suite and the certificate's key and signature algorithms; the other cipher suites the server accepts (the enumeration sample) are not added. Each algorithm is classified with one of three quantum safety labels.

| Label | Meaning | Example Algorithms |
|-------|---------|-------------------|
| `quantum-safe` | Assigned a NIST quantum security level of 1 or higher in QU.I.R.K.'s algorithm table | AES-256-GCM, AES-128, SHA-384, `hmac-sha2-512`, ML-KEM-768, ML-DSA-65, SLH-DSA-128, and the other ML-DSA, SLH-DSA and HashML-DSA parameter sets (for example `SLH-DSA-SHA2-128s`, `HashML-DSA-65`) |
| `quantum-vulnerable` | Assigned NIST quantum security level 0: asymmetric algorithms broken by Shor's algorithm, and legacy or weak primitives the table rates at level 0 | RSA (any size), ECDSA, `ecdh-sha2-nistp256`, DH-2048, X25519, SHA-256, SHA-1, 3DES; sized key names such as `ECDSA-256` or `RSA-8192`; the DNSSEC signing algorithms, including `ECDSAP256SHA256` and `ECDSAP384SHA384` (algorithms 13 and 14) |
| `unknown` | Algorithm name not recognized by the algorithm table, or one of the few table entries that carry no level | Unrecognized algorithm names; `sha1` |

**The green Safe badge's text is getting darker (Phase 165 tokens, applied in Phase 217; released
in 5.27.0).** On the dashboard's Certificates and Hardware pages,
the green fill behind labels such as `Safe` or `supported` is unchanged, but the text drawn on it
moves from white (2.30:1) to a dark foreground (7.40:1). The CBOM tab's own Safe badge uses a deeper
green with white text (4.83:1), and its quantum-safety graph labels follow the active theme (white
in the dark theme, dark in the light theme). The green still means quantum-safe; nothing about the
label's meaning changed, only its legibility.

> **Client Conversation — CBOM Quantum Labels:**
> "The CBOM — Cryptographic Bill of Materials — is an inventory of the cryptographic algorithms we found in use in your environment. Each algorithm is labeled quantum-safe, quantum-vulnerable, or unknown. Quantum-vulnerable doesn't mean you're at risk today — it means these algorithms would be broken by a large-scale quantum computer, and NIST's draft transition guidance (NIST IR 8547) schedules RSA and elliptic-curve algorithms to be disallowed after 2035. The CBOM gives you a roadmap of what to migrate."

### 6.1 Algorithm Inventory: FIPS Status and CMVP Coverage

The CBOM and the Technical Appendix's algorithm inventory each carry a **FIPS Status** for every algorithm. It has three values, written literally: `approved`, `non-approved` and `unknown`.

**Where the status comes from.** It is read from a sourced table, `quirk/compliance/fips_approved.py`, built from NIST SP 800-140C and SP 800-140D, SP 800-131A Rev. 2, FIPS 186-5, SP 800-186, FIPS 203, FIPS 204, FIPS 205, SP 800-227 and the FIPS 140-3 Implementation Guidance. It is a statement about the algorithm, not about a product: it is **not a CMVP validation**, and a server that offers an `approved` algorithm has not thereby been validated. The status does not depend on the quantum-safety label above. RSA reads `approved` at 2048 bits and up (below that, `non-approved`), even though it is quantum-vulnerable; ChaCha20-Poly1305 reads `non-approved` even though it is a modern cipher. The table states two assumptions: an ECDSA key size implies the matching NIST P-curve, and Diffie-Hellman group exchange uses safe primes. An algorithm name the table does not list reads `unknown`; that means "not assessed", not "failed".

**SSH ML-KEM hybrids.** The OpenSSH names `mlkem768x25519-sha256`, `mlkem768nistp256-sha256` and `mlkem1024nistp384-sha384` read `non-approved`, because the Implementation Guidance names only the TLS 1.3 hybrids. This reading is under review. `x25519mlkem768` reads `approved`.

**Cipher-suite strings read `unknown`.** In the report's algorithm inventory a row whose name is a whole cipher-suite string, such as `TLS_AES_256_GCM_SHA384` or `ECDHE-RSA-AES256-GCM-SHA384`, reads `unknown`, because the report does not split a suite into its parts. The CBOM does split a negotiated suite into algorithm components, and each component carries its own status. An ECDHE suite registers an X25519 key-agreement component, which is `non-approved` for key agreement, whatever curve the handshake actually negotiated; read that row as the builder's assumption, not as an observation of the curve.

**CMVP coverage.** The CMVP column of the inventory names validated modules from the bundled CMVP cache. Only **Active** certificates count as coverage. The cell reads one of these:

| Cell | Meaning |
|------|---------|
| Module names only | One or more Active modules cover the algorithm |
| Active names, then "Historical (not a current validation)" and names | Active modules exist, and older Historical certificates are listed after them for information |
| "No Active module in the CMVP catalog." then "Historical (not a current validation)" and names | Only Historical certificates exist: the algorithm has no current validation in the catalog |
| "Not in CMVP catalog" | The catalog has no certificate of any status for the algorithm |

A Historical certificate is never counted as current coverage and is never described as certified. The CBOM carries the same split: `quirk:cmvp-coverage` names Active modules only, and `quirk:cmvp-historical` names Historical ones. Revoked certificates appear in neither.

**Rows that are not TLS.** A row for a plaintext HTTP service, a service whose protocol could not be identified (`UNKNOWN`) or a probe that errored (`ERROR`) adds no protocol component to the CBOM, so the CBOM no longer shows a `protocol:tls` entry for them. For plaintext HTTP the CBOM carries one coverage note instead (`quirk:coverage-note`), and plaintext HTTP remains a HIGH finding in the findings table and the score.

---

## 7. Migration Roadmap

The migration roadmap organizes findings and recommendations into three planning horizons. This structure maps to the NOW / NEXT / LATER framework in the QU.I.R.K. report output.

| Horizon | Scope | Typical Timeline |
|---------|-------|-----------------|
| **NOW** | Active classical risks: remove plaintext HTTP exposure, triage high-impact findings, replace expired certificates, increase scan coverage, assign remediation owners and SLAs | 0–30 days |
| **NEXT** | Modernization work: classify unknown open services, renew near-expiry certificates, migrate self-signed certificates to managed PKI, disable legacy TLS versions, increase TLS enumeration coverage, automate evidence refresh | 31–90 days |
| **LATER** | Longer-horizon agility work: plan post-quantum (PQC/hybrid) certificate adoption, standardize mTLS lifecycle operations, establish crypto governance review | 90+ days |

Which items appear depends on what the scan found: only items whose trigger is present are listed. Up to three baseline process items (assign remediation owners and SLAs, automate evidence refresh, establish crypto governance review) are added, in that order, until six items are listed, and the governance item is always present, so a scan that triggers nothing shows exactly those three. A scan that observed no endpoints at all gets three placeholder items after those three (collect initial asset scope, run baseline discovery and fingerprinting, establish recurring readiness reporting), six items in all. The list never exceeds twelve items.

- **NOW** — Fix active classical security problems first. These are risks you have today, regardless of quantum. A client cannot justify deferring an expired certificate or plaintext HTTP service because "we'll handle everything during the quantum migration." The "Increase scan coverage" item appears whenever any scanned endpoint recorded a scan error, because that count is what lowers the Hygiene and Modern TLS subscores (§3.1, §3.2); its score lift is the points those errors cost. Its text counts scanned endpoints, for example "Only 9 of 12 scanned endpoints (75.0%) returned crypto evidence; the remaining 25.0% failed with a scan error." Closed ports, hosts that did not answer the liveness check and advisory rows are not scanned endpoints, so they neither trigger the item nor appear in its figures. Before the Phase 234 code review it appeared only when 20% or more of the probed endpoints had errors, so a large estate with a few errors lost points with no roadmap item.
- **NEXT** — Early quantum preparation that fits into the normal modernization cycle. Disabling legacy TLS, replacing self-signed certificates, and renewing near-expiry certificates are all work your team can do in regular sprint cycles without waiting for post-quantum standards to stabilize.
- **LATER** — Agility work that prepares the estate for algorithm migration, such as planning post-quantum (PQC/hybrid) certificate adoption and standardizing mTLS lifecycle operations, plus governance review. The roadmap item "Plan post-quantum (PQC/hybrid) certificate adoption" appears whenever certificate keys are classical (RSA, ECDSA or EdDSA) or undetermined, which replaced the earlier ECDSA-adoption item: ECDSA is classical too, so moving to it does not prepare an estate for quantum migration. The post-quantum standards themselves are NIST FIPS 203 (ML-KEM), FIPS 204 (ML-DSA), and FIPS 205 (SLH-DSA); for the dated federal deadlines see §16.

> **Client Conversation — Migration Roadmap:**
> "The migration roadmap is organized in three horizons. 'Now' items are things with known classical risk today — they need to be fixed regardless of quantum. 'Next' items are the early quantum-preparation work you can do in your normal modernization cycle. 'Later' items are the longer-horizon agility and governance work that sets you up for the post-quantum migration — the NIST FIPS 203/204/205 standards."

### 7.1 Score-Lift and the Projected Score (Phase 201, LIFT-01..LIFT-05)

Every roadmap item that can carry a quantified score movement shows a `(+N pts)` badge next to
its title. **This is not a heuristic points table.** `(+N pts)` is the number of points the readiness
score of this exact scan would rise if that one item — and only that one item — were resolved,
computed by re-running the real, unmodified scoring function (`compute_readiness_score`) a second
time over a copy of the scan's own evidence with that item's underlying findings marked resolved. The number is a genuine
second scoring pass, not a lookup table or a fixed weight assigned to a finding category.

**Why some items carry no number at all.** Nine kinds of roadmap item can be modeled this way as
of Phase 201. Five cannot, because resolving them changes no input the scoring model reads: three
process/governance items (assigning remediation owners and SLAs, automating evidence-refresh
cadence, establishing crypto governance review) and two coverage/lifecycle items (increasing TLS
enumeration coverage, standardizing mTLS lifecycle operations). These five items render with **no
badge at all** — never `0 pts`, never a dash, never "N/A." A blank means "not measurable by the
scoring model," not "worth zero." Treat the absence itself as information: it tells you the item
is real remediation work that the score simply has no input for, not that the item is unimportant.
An item that can be modeled but would raise the score by zero points on this scan also shows no
badge.

**"Projected score if all items resolved: {N}"** is a separate number from the sum of the
per-item badges, and it is deliberately not their sum. It comes from exactly one additional,
independent rescore — the same evidence, with every resolvable item's findings marked resolved
simultaneously, scored once. It can be smaller than adding up the individual `(+N pts)` badges:
each of the six subscores is capped, so once a subscore reaches its ceiling, a second item that
would have pushed it further has nothing left to add in the aggregate, even though that same item
shows a real, positive number on its own. It can also be larger: while an open CRITICAL or HIGH
finding keeps the score under one of the §3.6 ceilings, resolving only some other item (an expired
certificate, say) lifts the score only a little, whereas resolving everything at once also lifts
the ceiling. Read the projected score as "the level this scan could reach," not as "what you get
by adding up the badges."

**Neither number moves the readiness score you see today.** The badge and the projected score are
both advisory simulations, machine-firewalled from every real score surface — the scan's stored
score, its `score` block in the intelligence JSON, and its API response are computed exactly as
they always were, before this phase existed. Every surface that shows the projected score carries
this line, verbatim:

> Advisory — this projection is a simulation and does not affect the readiness score.

**Where you'll see both numbers:** the CLI roadmap markdown, the scorecard's top-3 "Next 30–60
days" actions (per-item badge only), the HTML and PDF reports, the DOCX report, the dashboard's roadmap detail panel
(per-item badge) and its Projected Score card (aggregate), and the print/export view.
`tests/test_score_lift_cross_surface_numbers.py` checks that the CLI markdown, HTML, DOCX and
dashboard roadmap numbers agree for one set of evidence scored with default weights. They also
agree when `intelligence.calibration_overrides` is set: the dashboard's roadmap numbers use the
profile and overrides the scan recorded when it ran, as the reports do (§3.6, "One scan, one
calibration"). The dashboard now runs its TLS certificate checks
only on TLS rows, as the report does, so certificate data on email, broker, code-signing, S/MIME,
AD CS, Vault, cloud (AWS, Azure, GCP and Cloud SQL), JWT and OpenAPI rows no longer produces
dashboard-only findings. Both surfaces now build their findings from one shared evaluator, so
they list the same findings for one scan: the same titles at the same severities for TLS, SSH,
HTTP, email, broker, code-signing, Kerberos, DNSSEC, SAML, JWT, S/MIME and AD CS rows, for a row
whose scan errored, and for the container crypto-library findings (end-of-life OpenSSL, outdated
Python `cryptography`; one row per package, mostly LOW or MEDIUM; since Phase 279 the Findings protocol
filter has a Containers option). A repository test compares the two surfaces on every severity, not only HIGH and
CRITICAL, across a fixture set covering every finding title, and checks that neither surface
depends on the order rows were stored in. Several rows at one host and port that yield the
same finding are one finding on both surfaces: the dashboard uses the report's rule (same title and same report
recommendation), so two undersized RSA keys of different sizes, or TLS 1.0 and TLS 1.1 rows, at one address are one
finding even though the dashboard's text names each row's own key size or version. A skipped scanner or connector is a coverage gap
in the report and adds nothing to the dashboard Findings page. A customized list of
TLS-designated ports (`scan.tls_designated_ports`) now applies on every surface (Phase 266): the
merged-sensor view, notifications, Trends and the dashboard's per-scan views read the console's
config and show "HTTP on TLS-designated port" as the report does. One case can still differ: those
surfaces re-derive with the console's current ports, so a scan run with a per-job config override
or another `--config` whose designated ports differ shows the finding in its own report but not
there (or the reverse). An endpoint whose TLS handshake failed raises only "TLS
handshake blocked assessment"; one whose scan failed after a completed handshake keeps the findings it observed (a
legacy version, an expired or self-signed certificate, and so on, which can be HIGH or CRITICAL) beside "TLS
capability enumeration incomplete", on both surfaces. The scheduled-scan drift notification now uses the Trends
page's score.

**Precondition: the four-surface equality guarantee assumes unmodified templates (999.112).**
The numeric-equality guarantee described above — the same badge and the same projected score on
every one of the CLI, HTML/PDF, DOCX, and dashboard surfaces — holds only for **unmodified**
report templates. The operator [`report.template_dir`](configuration.md#report-block-phase-200-v525--rpt-01rpt-02rpt-03rpt-04)
override (RPT-02) is a **full-file** template override, not a section-level patch: an
operator-authored `.j2` template can omit the migration roadmap section entirely, and nothing in
the render pipeline validates that the section is present in the output. The report still renders
successfully, with the score-lift roadmap simply absent — no error, no warning, and no test flags
the omission. For a consulting-grade deliverable this means a client-facing report can ship
missing the score-lift roadmap without any signal that it happened; an operator supplying a custom
`template_dir` must manually verify the roadmap section survives in the rendered output before
delivering it to a client.

**The console "Migration Waves" table's second column changed meaning (BACK-51 / LIFT-04).**
Before Phase 201, that column counted raw *findings* bucketed by severity (Critical/High/other),
computed independently of the roadmap shown everywhere else in the report. As of Phase 201 it
counts roadmap *items* per NOW/NEXT/LATER phase, using the exact same categorization
(`build_phased_roadmap()`) that already fed the CLI markdown, HTML, DOCX, and dashboard roadmap
sections — the column is labeled "Items," not "Findings," to make that change legible on sight. A
report generated before Phase 201 and one generated after it can show different NOW/NEXT/LATER
counts for what looks like the same underlying findings, because the two are now counting
different things by design: items to act on, not findings to triage.

> **Client Conversation — Score-Lift and Projected Score:**
> "Each roadmap item that carries a number — the '+N pts' badge — is a real second scoring pass:
> we re-run the actual scoring engine as if that one item were already fixed, and show you the
> difference. It's not a guess or a fixed point value per finding type. Some items don't carry a
> number at all — that's honest, not an oversight: those are process items like assigning owners
> or automating evidence refresh, and our scoring model has no input to move for them. The
> 'Projected score if all items resolved' number at the top is a single independent rescore with
> everything fixed at once — it won't match adding up the individual badges: it can be smaller,
> because our six subscores each have a ceiling and two fixes can compete for the same headroom,
> or larger, because clearing an open critical finding also lifts the cap on the whole score. And
> to be clear: none of this changes the score you see today. It's a simulation, labeled as one
> everywhere it appears."

---

## 8. Compliance Summary

QU.I.R.K. now maps each finding to **PCI-DSS 4.0.1, HIPAA 45 CFR, and FIPS 140-3** control references and renders them in a "Compliance Summary" section of the HTML report and the PDF printed from it (the DOCX report and the dashboard's Export PDF have no such section). This makes the report directly usable as evidence in client compliance assessments — the assessor doesn't have to translate technical findings to control language.

The section is grouped into three framework subsections (PCI-DSS 4.0.1, HIPAA 45 CFR, FIPS 140-3). Each subsection renders a table with four columns: **Severity**, **Finding**, **Control reference + version** (e.g., `4.2.1` at `4.0.1`), and a **Source URL with the last-verified date**. The source URL points to the authoritative regulator publication (PCI Security Standards Council, the eCFR, or NIST CSRC) — never a third-party summary — so an assessor can click through and confirm the control text directly.

A separate "**Findings without compliance mapping**" subsection lists any findings whose title is not in `COMPLIANCE_MAP`. This surfaces coverage gaps so the assessor (or the operator preparing for the engagement) can confirm whether the absence is intentional — informational findings, observability advisories, scan-error categories — or a real gap that needs a mapping update before the report ships.

The compliance map also carries ISO 27001:2022 and SOC2 CC entries, which `quirk compliance status` lists but the Compliance Summary section does not render. The compliance map's review cadence and upgrade procedure for regulator revisions is documented in `docs/operators-guide.md` §7, "Compliance Map Maintenance".

Operators can verify compliance map freshness before a client engagement by running `quirk compliance status` (use `--format json` for machine-readable output). The command prints each framework's map version, `last_verified` date, and source URL, so the operator can confirm the map hasn't gone stale (default staleness threshold: 365 days) since the last release.

> **Client Conversation — Compliance Summary:**
> "We've mapped each finding to the controls your auditor cares about — PCI-DSS, HIPAA, and FIPS 140-3. Each row links back to the regulator's official publication so your assessor can confirm the control text directly. The 'Findings without compliance mapping' section is intentional transparency — it tells you which findings are informational versus which are unmapped gaps we're actively closing."

---

---

## 9. QRAMM Governance Assessment Section

The dashboard's Export PDF (the `/print` page) includes a QRAMM (Quantum Readiness & Maturity Model) Governance Assessment section that begins on a new page after the Migration Roadmap and, when the scan has hardware findings, after the Hardware PQC Advisory section (§10). The HTML, PDF and DOCX reports written by the scanner (§26) do not include this section. This section is intended to be read alongside the technical findings — it gives executives and CISOs the governance context for the scanner-derived crypto inventory.

### What the section contains

- **Radar chart (inline SVG)** — Rendered first in the section. A four-axis polygon plotting the four QRAMM dimensions: CVI (Cryptographic Visibility & Inventory), SGRM (Strategic Governance & Risk Management), DPE (Data Protection Engineering), and ITR (Implementation & Technical Readiness). The polygon shows the session's raw dimension scores on a 0–4 scale; closer to the outer edge means higher maturity. A Not assessed dimension is still plotted at 0.
- **Executive intro paragraph** — A one-sentence summary identifying that the section reflects the most recent completed QRAMM assessment.
- **Dimension Scorecard table** — Four rows (one per dimension) with an Assessment chip (Scanner-measured, Self-assessed, Not assessed or Stale — recalculate), raw score and weighted score, followed by one "Overall maturity" line that reads the maturity level, the overall score and "N of 4 dimensions assessed", for example "Overall maturity: Below Basic (0.67) — 3 of 4 dimensions assessed". When the saved score is stale, the line reads "Overall maturity: Stale — recalculate" instead, with no maturity level, number or count. A Not assessed or Stale row shows "—" for both scores, because the stored 0.0 is a placeholder and a stale score no longer describes the answers. When any dimension is stale, a line under the table reads "Stale — recalculate: answers changed after this score was saved."
- **Compliance Framework Coverage summary** — An 8-row table, one row per framework: NIST PQC Standards, NSM-10, CNSA 2.0, ISO 27001:2022, ETSI Quantum-Safe, PCI-DSS v4.0, Common Criteria, and BSI TR-02102. Its columns are Scanner-measured, Self-assessed, Not assessed and Stale — recalculate, and each cell is the integer count of that framework's practice areas in that state, so a reader can see how much of each framework rests on scanner evidence and how much on self-assessment. The caption above the table reads "Counts are practice areas per framework, grouped by how each was assessed." The footnote below it is the sentence quoted under Coverage caveat.
- **Per-framework practice detail** — Below the summary table, eight subsections (one per framework) flow continuously, with no forced page break between them. Each lists every practice area with its dimension, relevance score and an Assessment chip. A Not assessed row shows "—" for its relevance score.
- **Assessment chips** — The states print differently in black and white: Scanner-measured is a solid filled chip, Self-assessed a solid outline, and Not assessed a dashed grey outline. A Stale — recalculate chip uses the same dashed grey outline as Not assessed, with its own text. The state is always written out as text, never shown by colour alone.

Before Phase 231, a print export of a scored session failed to load its QRAMM data: the page requested the score with a GET on a POST-only route, so the page never finished loading and the PDF export timed out. The page now reads the persisted score from `GET /api/qramm/sessions/{id}`.

### When no QRAMM assessment has been completed

The QRAMM section heading still appears in the PDF, but the body shows only:

> "No QRAMM assessment completed — run an assessment from the dashboard to populate this section."

This keeps the PDF structure consistent across all engagements and signals that the QRAMM capability exists.

### Coverage caveat

CVI is scanner-measured: QUIRK's scanner informs it with cryptographic visibility from real findings. Answered SGRM, DPE and ITR dimensions are the operator's self-assessment from the dashboard's QRAMM questionnaire. They are scored at full weight, but no scanner evidence backs them, so read them as the client's own account of its governance. Any dimension with no answered question, CVI included, is Not assessed: the scorecard shows no score for it instead of a 0.0 that reads as maturity level 1. Since Phase 279 the same rule is applied to each practice area (see §32.5): a practice area with no answered question is Not assessed even when other areas of its dimension have answers. Since Phase 234 the overall QRAMM score is the mean of the **assessed** dimensions only. A Not assessed dimension is left out of the average instead of counting as 0, and every surface that shows the overall (the dashboard Scorecard tab, this print section and the API's `dimensions_assessed` field) states how many dimensions it rests on: "N of 4 dimensions assessed". With no dimension assessed the overall is pending (shown as "Indeterminate"), never 0.

**Maturity label below 1.0.** The overall's label comes from the QRAMM maturity levels: Basic from 1.0, Developing from 1.5, Established from 2.5, Advanced from 3.5 and Optimizing from 3.95. An overall below 1.0 reads **Below Basic**, because it sits under Basic's own floor. This is common for a partly answered assessment: a dimension's score is the weakest of its practice areas, and an unanswered practice inside an answered dimension scores 0, so a dimension with a few answers can score 0.0. Before the Phase 234 code review such an overall read "Basic".

**Stale — recalculate.** A saved score records how many questions were answered in each dimension and the value of each answer. If a dimension's answered count or any of its answer values changes after the score was saved, that dimension reads "Stale — recalculate" until **Calculate Score** is run again. A stale dimension is never shown as Self-assessed and never counts toward a maturity level, because its saved score no longer describes its answers. The overall of a stale score reads "Stale — recalculate" too, on the Scorecard tab, on the print page and in the API (`score_overall_state` is `stale`), never a maturity level or "N of 4 dimensions assessed". Re-answering a question that was already answered, with a different value, marks its dimension stale too. A score saved by an earlier version recorded only the counts, so for it only a change in the number of answered questions is detected until it is recalculated.

**Scores saved before this release.** A QRAMM score saved before Phase 234 carries no answer counts and its stored overall still averaged a Not assessed dimension in as 0. No surface shows it as a maturity level: its overall reads "Recalculate to apply the updated overall", and every answered dimension of that session reads "Stale — recalculate", because without saved counts newer answers cannot be ruled out. Both clear when the session is scored again. The print page and the dashboard Scorecard tab both read the saved score: when the QRAMM page opens for a session that already has a saved score, the Scorecard shows it straight away, so this state appears there without a new Calculate Score. A score calculated during the current visit is never replaced by the saved one.

The footnote in the PDF states which dimensions are measured and which are self-assessed:

> CVI rows are measured from QUIRK scanner evidence; SGRM, DPE and ITR rows show self-assessed answers; any practice area with no answered question reads "Not assessed".

> **Client Conversation — QRAMM Governance Assessment:**
> "The QRAMM section of the PDF gives you the governance layer — how your organization's policies, processes, and readiness posture map to the cryptographic risks we found in the technical scan. The radar chart shows maturity across four dimensions. CVI — Cryptographic Visibility — is the only dimension informed directly by the scanner findings. The other three dimensions reflect your answers in the assessment questionnaire. If you haven't completed an assessment yet, that section will show a placeholder — we can walk through it together after the technical findings review."

### Dashboard QRAMM tabs

The dashboard's QRAMM Assessment page uses the same states on its Compliance Map and Scorecard tabs, with the same footnote sentence, so the dashboard and the PDF never disagree about which dimensions were assessed. If the question catalog fails to load, the page shows an error strip, "The question catalog could not be loaded. Select Reload Questions to try again.", with a **Reload Questions** button, and the Scorecard says "The question catalog could not be loaded, so per-dimension progress is unavailable." in place of a dimension table that would read every dimension as unanswered. The Dimension Radar labels a dimension that was not assessed "(not assessed)" on a second line by its name (above it on the top axis, so it never runs into the grid), and the Compliance Map tab carries the caption "Scores appear after Calculate Score." until a score exists. See `docs/operators-guide.md` §22 for how the tabs behave, including the refresh after Calculate Score.

---

## 10. Hardware Inventory

QUIRK fingerprints network and IoT devices — switches, routers, and similar equipment — on every SSH endpoint a fresh scan finds (the SSH banner first, then, while the vendor is still unidentified, the HTTP management page and then an SNMP probe; a resumed run that reloads the SSH stage from the database does not re-fingerprint), and on more hosts when the Modbus, BACnet or bulk SNMP probes are enabled. Fingerprinted devices are recorded in the CBOM and surfaced in the dashboard as a structured DEVICE/FIRMWARE component hierarchy alongside the algorithm inventory.

**The PDF prints the hardware section expanded.** The PDF report is a print of the HTML report. In the HTML report the Hardware PQC Advisory section is a collapsed `<details>` block that you click to open.
The PDF prints that section expanded: the device table, its SNMP, Modbus, BACnet, Bridge Status and CVEs columns, and the caveat paragraphs described in §10.4–§10.7 all appear in the PDF.
The HTML report file itself stays collapsed.

**The dashboard Export PDF carries the Hardware PQC Advisory too (Phase 259).** The Export PDF (the `/print` page, §26) now has a Hardware PQC Advisory section. It starts on a new page after the Migration Roadmap and before the QRAMM section (§9). It is built from the `hardware_findings` list in `/api/scan/latest`, and it matches the CLI report's section: the same heading, the "not included in readiness score" label, the advisory caption, the same 13 columns (Tier, Vendor, Model, Host:Port, PQC Status, Confidence, EOL Date, Planning Window, SNMP, Modbus, BACnet, Bridge Status, CVEs), the same tier order, and the same conditional notes: the bridge caveat when a device is `upstream_mitigated`, the OT probe-abort caveat, the CVE note when a CVE lookup ran, and the partial re-probe banner for a check-in scan. When the firmware CVE catalog is past its 30-day window, the section shows the same staleness caveat with the catalog's `last_verified` date (`/api/scan/latest` now carries `cve_snapshot_stale` and `cve_last_verified` for this). A scan with no hardware findings has no Hardware PQC Advisory section in the Export PDF, as in the CLI report. A test pins the shared wording and columns to the CLI report's.

**Devices found only by the SNMP sweep (Phase 259).** A device that only the bulk SNMP sweep found, with no SSH endpoint, now gets the same catalog PQC status and confidence that fingerprinting gives the same `sysDescr`; before Phase 259 it stayed `unknown`. On the first scans after upgrading, such a device can record one `tier_crossing` event in Recent Lifecycle Changes (§10.10), for example a Palo Alto firewall moving from Tier 2 to Tier 1, and a vendor can record one `pqc_status_change` in Vendor PQC Status Trends (§10.13), for example `unknown` → `partial`. Both are one-time churn from the new rating, not a change on the device; the vendor trend event could also fire before Phase 259, when sweep and fingerprint ratings disagreed. No `cve_delta` event fires for an SNMP device because of the upgrade. See `docs/operators-guide.md` §9.7 and §9.10.

### 10.0 Per-Scan and Fleet-Wide Hardware Views (Phase 262)

Every hardware surface is either **per-scan** (it shows the devices one scan found) or **fleet-wide** (it shows every device on record across all scans). Before Phase 262 the two were mixed: a report could list a device that a different scan found. They are now separate.

| Per-scan surfaces (one scan's own devices) | Fleet-wide surfaces (all scans) |
|---|---|
| The CLI report, including the PDF and DOCX built from it | The dashboard Hardware page |
| The dashboard `/print` page and Export PDF | `GET /api/hardware/drift` and `GET /api/hardware/vendor-trends` |
| The per-scan CBOM | The check-in re-probe (`--check-in`, `docs/operators-guide.md` §9.9) |
| The merged sensor CBOM, over the union of its own sensor pushes | The Compare page's "Fleet-wide hardware changes between these two scans' dates" block |
| Exposure-map hardware edges | |
| The report's Recent Lifecycle Changes and Vendor PQC Status Trends sections | |

**The rule for a per-scan report.** It shows only the devices that scan itself found with a successful probe. A device whose probe failed in this scan is absent from this scan's report; another scan's observation of it is never carried into the device list. A sensor session's hardware is the devices reported by the pushes behind that session's endpoint rows, and the merged sensor CBOM covers the union of its own pushes only (a push that carried hardware but no endpoint rows is not included). The Hardware page is where you see a device across scans: a device missing from one scan's report but on the Hardware page was found by a different scan, a check-in or a sensor push, and the page's "Last seen in scan" column names which.

**The report's Recent Lifecycle Changes section compares this scan's own rows only.** It does not read the fleet-wide drift events, which are computed across every scan on record for an address. It applies the same change rules (§10.10) to the rows this scan itself wrote for each device. So if two engagements in one database probed the same address and port (for example the same private address `10.0.0.1:22` at two clients), neither engagement's report shows a change whose old value came from the other engagement's observation. The cost is that the section lists a change only when this scan recorded a device more than once; a scan that saw each device once shows no changes there. Changes across scans are on the dashboard Hardware page, which is fleet-wide.

**Legacy rows (before 5.33).** Hardware rows written before 5.33 carry no scan key. They appear only in fleet-wide views, labelled "Scan not recorded (before 5.33)". They never appear on a client deliverable (a scan report, `/print`, Export PDF or either CBOM). They are never deleted and never backfilled; the retention purge described in §10.9 is unchanged, and purging older rows is an operator decision, not a feature.

### 10.1 The DEVICE / FIRMWARE Component Hierarchy

Each hardware device found during a scan is represented by two linked components in the CBOM:

**DEVICE parent component** — the device identity. The CBOM component name is formatted as `"{vendor} {model}"` (for example, `"Cisco Catalyst 9300"`). A missing vendor or model is treated as `Unknown`, so the name never contains the literal text `None`. A device with neither an identified vendor nor a model is named `"Unknown Device at {host}:{port}"`. A known vendor with no recorded model is named `"<Vendor> Unknown"` (for example `"Cisco Unknown"`), and `quirk:hw-model` is set to `Unknown`. The DEVICE component carries the `quirk:hw-tier` property, which holds the CNSA 2.0 remediation tier assigned to that device class.

**FIRMWARE child component** — the endpoint detail found at the probe address. The CBOM component name is formatted as `"hw:{host}:{port}"` (for example, `"hw:192.168.1.1:443"`; an IPv6 host is bracketed, `"hw:[host]:port"`). The FIRMWARE component carries these properties:

- `quirk:hw-vendor` — vendor name from device fingerprinting (SSH banner, HTTP, SNMP, Modbus or BACnet)
- `quirk:hw-model` — model name from device fingerprinting
- `quirk:hw-pqc-supported` — whether the device has a known PQC firmware upgrade path
- `quirk:hw-remediation-tier` — CNSA 2.0 tier assigned to this endpoint
- `quirk:hw-bridge-status` — crypto-bridge status, when crypto-bridge detection applies
- `quirk:hw-snmp-oid` — raw sysObjectID OID string, when SNMP fingerprinting was used
- `quirk:hw-snmp-version`, `quirk:hw-snmp-auth-protocol`, `quirk:hw-snmp-priv-protocol` — the negotiated SNMP mode and the SNMPv3 protocol names (never secrets), when present
- `quirk:hw-modbus-vendor`/`-model`/`-firmware` and `quirk:hw-bacnet-vendor`/`-model`/`-firmware` — OT/ICS fingerprint values, when a Modbus or BACnet probe identified the device
- `quirk:hw-cve-ids` and `quirk:hw-cve-confidence` — matched firmware CVE IDs (comma-separated) and the overall confidence label, when any CVE matched

**Reading the Hardware Inventory section of the dashboard CBOM tab**

The Hardware Inventory section appears in the CBOM tab's Table view, below the existing algorithm table on the same scrollable page (there is no separate sub-tab for it). It is not scoped to the scan you are viewing: like every Hardware Inventory surface it lists each device's most recent successful observation from the whole database (§10.9), so it is omitted only when the database holds no such device. Each device appears as two rows, mirroring the CBOM's DEVICE/FIRMWARE pair: a `[DEVICE]` row and, beneath it, a muted `[FIRMWARE]` row. Both rows show the same six fields below.

| Field | Meaning |
|-------|---------|
| `host` | IP address or hostname of the probed endpoint |
| `port` | Port number of the probed endpoint |
| `vendor` | Device vendor from fingerprinting (e.g., `"Cisco"`, `"Juniper"`, `"Unknown"`) |
| `model` | Device model from fingerprinting (e.g., `"Catalyst 9300"`, `"Unknown"`) |
| `pqc_status` | Whether the device has a known PQC upgrade path: `"supported"`, `"partial"`, `"unsupported"`, or `"unknown"`. Today the hardware catalogs assign only `"partial"` or `"unsupported"`, and a device no catalog entry matches is `"unknown"`. `"supported"` and `"VENDOR-SILENT"` are also valid values (the data model lists both, and tier assignment and the `/hardware` page handle them), but no catalog entry assigns either today. |
| `remediation_tier` | CNSA 2.0 remediation tier: `"Tier 1"`, `"Tier 2"`, `"Tier 3"`, or `"Tier N/A"` |

### 10.2 Hardware Findings Are Advisory-Only

Hardware devices appear in the CBOM and on the dashboard, but **do not contribute points to any subscore**. They are advisory-only findings. CNSA 2.0 remediation tiers are informational guidance shown in the Hardware Inventory — not inputs to the numeric quantum-readiness score, and not items in the NOW/NEXT/LATER migration roadmap, which is built from service-level evidence only. The score measures the cryptographic posture of scanned services and endpoints; hardware device tiers are informational guidance layered on top of that posture.

> **Client Conversation — Hardware Devices Detected:**
> "The hardware devices we found are captured in the CBOM and assigned CNSA 2.0 remediation tiers — those are the Tier 1 through Tier N/A labels you see in the Hardware Inventory section. They're advisory findings, which means they sit alongside your remediation plan rather than inside the numbers: they don't change the quantum-readiness score or the migration roadmap. The score measures your services' and endpoints' cryptographic posture — TLS health, certificate validity, algorithm agility. Hardware device tiers are a separate informational layer that tells you which network devices need to be replaced or upgraded on the quantum timeline, but they don't feed into any subscore. So yes, the score stayed the same when we found those devices — that's by design."

**Planning Window.** The per-scan report's Hardware PQC Advisory section opens with this note:

> Listed for post-quantum migration planning only. Planning windows are QU.I.R.K. targets, not NSA CNSA 2.0 deadlines.

Each CNSA 2.0 remediation tier maps to one planning window. The years are QU.I.R.K.'s own migration planning targets, not dates set by NSA:

| Tier | Planning Window |
|------|-----------------|
| Tier 1 | Replace by 2030 |
| Tier 2 | Firmware upgrade 2030–2033 |
| Tier 3 | Monitor; re-evaluate 2033+ |
| Tier N/A | EOL before PQC migration window |

Where each surface shows it:

- **HTML report:** the hardware table has a "Planning Window" column holding the string for the device's tier. The PDF is a print of the HTML report, so it shows the same column.
- **DOCX report:** the section carries the same note, but its hardware table has no Planning Window column.
- **Dashboard API:** each entry in `hardware_findings` (from `GET /api/scan/latest`) carries the planning window in its `remediation` field. A tier outside the four above gets "Review device PQC roadmap". The dashboard's Hardware Inventory tables do not show this field.

### 10.3 Enabling Hardware Scanning

The bulk SNMP sweep, which probes every host the TLS, SSH and PQC phases found, is disabled by default (`enable_snmp` is `false`), and every SNMP probe needs the `[hw]` optional extra. Hardware fingerprinting also sends an SNMP probe (SNMPv3 first when an `snmp_v3_credentials` entry applies, then SNMPv2c) to an SSH host whose banner and HTTP management page did not identify a vendor, but only when `enable_snmp` is on. The v2c community is the configured `snmp_community` when you set one explicitly, otherwise the `QUIRK_SNMP_COMMUNITY` environment variable, otherwise `public`. With `enable_snmp` off no SNMP packet is sent by fingerprinting (see the `No SNMP` and em-dash rows in §10.4). For configuration steps — including enabling SNMP, setting the community string, understanding CNSA 2.0 tier definitions, and crypto-bridge detection — see `docs/operators-guide.md §9` (§9.1 Enable SNMP Scanning, §9.2 CNSA 2.0 Remediation Tiers, §9.3 Crypto-Bridge Detection).

### 10.4 SNMP Version / Security-Level Column (Phase 139)

As of Phase 139, HTML and DOCX Hardware Inventory tables (headed "Hardware PQC Advisory" in the reports) and the dashboard `/hardware` table
include an **SNMP** column showing the negotiated SNMP version and security level for each
probed endpoint. This reflects the v3 → v2c → none fallback ladder documented in
`docs/operators-guide.md` §9.1.1, and is distinct from — and independent of — the
`pqc_status`/`remediation_tier` advisory columns.

| Label | Meaning |
|-------|---------|
| `v3 auth+priv` | SNMPv3 succeeded with **both** authentication and encryption (privacy) negotiated — the strongest supported mode. The `snmp_auth_protocol`/`snmp_priv_protocol` names are listed only for the keys that were actually negotiated, and never on a failed probe. |
| `v3 authNoPriv` | SNMPv3 succeeded with authentication but **without** encryption (privacy): the credential has an authentication key and no privacy key. The requests are authenticated but the traffic is not encrypted. Only the authentication protocol is recorded; no privacy protocol is listed. |
| `v3 noAuthNoPriv` | SNMPv3 succeeded with **neither** authentication nor encryption: a credential with no authentication key, which carries essentially the same trust posture as an SNMPv2c community-string scan. Do not read this label as "v3 was secured." Rows stored by earlier versions may label an authNoPriv result as `v3 noAuthNoPriv` and may list a privacy protocol that was never negotiated; those rows are not rewritten. |
| `v2c` | The endpoint was scanned with plain SNMPv2c (community string) — no `snmp_v3_credentials` entry applied to this host (neither a host entry nor a `default` entry), so v3 was never attempted, and the v2c probe returned at least one of sysDescr, sysName or sysObjectID. This is the original, still-fully-supported scanning path from v5.8. |
| `v3 failed → v2c` | A `snmp_v3_credentials` entry (for this host, or the `default` entry) **was** configured, but the v3 attempt failed (for example bad username or passphrase), and QUIRK fell back to a v2c probe. The label records the failed v3 attempt whether or not the v2c fallback then answered. **This signals a real credential problem worth investigating** — it is not the same as an intentional v2c-only scan and should not be dismissed as normal. |
| `v3-protocol-mismatch` | A v3 credential was configured, but the device offered only authentication or privacy protocols weaker than the configured ones, so v3 was refused and QUIRK probed v2c for continuity. This is a distinct crypto-hygiene finding about the device, not a credential typo. It is shown as the raw value. |
| `No SNMP` | An SNMP probe was sent and none of sysDescr, sysName or sysObjectID came back: the host did not answer. The bulk SNMP sweep records this label on a host that already has a hardware row; a silent host with no row gets no row. |
| `—` (em-dash) | SNMP was never attempted for this device: `enable_snmp` was off, the `[hw]` extra (pysnmp) is not installed so no packet could be sent, or the device was found only by the Modbus/BACnet probes and its host is not a TLS, SSH or PQC target. An em-dash is not the same as `No SNMP`, which means a probe was sent and nothing answered. With `enable_snmp` on, the bulk SNMP sweep also probes the host of a device that its SSH banner or HTTP management page had already identified, and records the result (label and sysDescr) on that device's row. When fingerprinting already sent SNMP to another port of the same host, the sweep does not probe again: it copies that result onto the host's other rows. |

> **Client Conversation — SNMPv3 vs SNMPv2c:**
> "The SNMP column tells you how strongly each device's management interface was authenticated during the scan. `v3 auth+priv` is the gold standard — encrypted and authenticated. `v3 noAuthNoPriv` looks like v3 but the traffic is not encrypted, and without an authentication key it offers no real security improvement over the plain community-string scan, so don't read too much into the version number alone. And if you see `v3 failed → v2c`, that's worth a follow-up — it means we had credentials configured for that device and they didn't work, which is different from simply not having configured v3 credentials at all."

### 10.5 SNMP-Confirmed Bridge Mitigation (Phase 140)

As of Phase 140, the crypto-bridge annotation introduced in §9.3 of `docs/operators-guide.md`
has a second, stronger status alongside `partial_only`: `upstream_mitigated`. Both values are
advisory-only and both appear in the same Bridge Status column/badge across the HTML, DOCX
and dashboard `/hardware` surfaces, and in the PDF, which prints the hardware table expanded (see the note at the top of §10).

| `bridge_status` | Badge label | Color | What it means |
|------------------|-------------|-------|----------------|
| `partial_only` | "Partial (assumed)" | Amber | A PQC-capable gateway (`pqc_status` `partial` or `supported`) and a legacy backend (`unsupported`, `VENDOR-SILENT` or `unknown`) were both found on the same /24 subnet (proximity heuristic — see §9.3); every PQC-capable and legacy device in that /24 gets this status. No confirmation that traffic actually flows through the gateway. |
| `upstream_mitigated` | "SNMP-confirmed" | Blue | The paired gateway's own ARP table (`ipNetToMediaTable`, walked via SNMP) was found to list the legacy backend's IP address — a stronger, evidence-gated signal that the legacy device sits behind the gateway on this network segment. |

**`upstream_mitigated` is never auto-assigned from subnet co-presence alone.** It requires SNMP
evidence collected from the gateway itself (a sensor-side ARP-table walk against
`ipNetToMediaTable`, OID `1.3.6.1.2.1.4.22.1.2`) that lists the legacy device's IP. If that
evidence is absent or doesn't match, the pair stays `partial_only` — QUIRK never guesses.

**The mandatory caveat.** Every Hardware Inventory table where `upstream_mitigated` renders — HTML, DOCX,
and the dashboard `/hardware` tab (as a tooltip and an inline banner) — carries this verbatim
sentence:

> "Based on SNMP-derived network-path evidence; not independently confirmed by traffic inspection."

The CLI executive summary carries a longer paraphrase of this caveat instead of the verbatim sentence.
The CBOM's `quirk:hw-bridge-status` property and the dashboard exposure map's hardware crypto-bridge edges (drawn only for `upstream_mitigated` devices) show the status with no caveat.

This is intentional: SNMP ARP-table evidence is a network-path signal, not a traffic-inspection
confirmation (e.g. packet capture or flow analysis). Treat `upstream_mitigated` as a stronger
signal than `partial_only`, not as an unqualified guarantee of end-to-end quantum-safe coverage.

**Blue, never green.** The `upstream_mitigated` badge uses blue, deliberately never the green
"fully resolved" color used elsewhere in the report — a confirmed bridge is still advisory
context, not a clean bill of health.

**Score impact: none.** Like `partial_only`, `upstream_mitigated` does **not** reduce the
device's remediation requirement and does **not** affect the quantum-readiness score. The legacy
backend still needs replacement or firmware upgrade per its CNSA 2.0 tier (§9.2). The bridge
annotation — at either status — is advisory context about network topology, never a mitigation
credit.

> **Client Conversation — `upstream_mitigated`:**
> "You'll notice some devices show a blue 'SNMP-confirmed' badge instead of the amber 'Partial
> (assumed)' one. That means we found direct SNMP evidence — the gateway's own ARP table lists
> that legacy device — rather than just inferring it from subnet proximity. It's a stronger
> signal, but it's still based on network-path evidence, not traffic inspection, and it doesn't
> change the readiness score or the remediation timeline. The legacy device still needs to be
> replaced or upgraded on schedule."

### 10.6 Modbus / BACnet OT-ICS Columns (Phase 141)

As of Phase 141, HTML/DOCX Hardware Inventory tables (and the dashboard `/hardware`
table) include two additional columns — **Modbus** and **BACnet** — placed immediately
after the SNMP column (§10.4) and before the Bridge Status column (§10.5). Each renders
one of the states below, independently for its own protocol:

| State | Badge (dashboard; the reports show the same text without colour) | Meaning |
|-------|-------|---------|
| Identified | Modbus: blue. BACnet: purple. | Vendor/model/firmware successfully read via that protocol's fingerprint probe. Hover for the vendor/model string. |
| No response | Gray | The probe was attempted (flag on, port/Who-Is gate satisfied) but got no answer: for Modbus the client could not connect; for BACnet no I-Am reply arrived within the Who-Is timeout. A timeout raised during the Modbus connect or request, or during the BACnet property reads, is **Probe aborted** instead. |
| No match | Gray | A response was received but carried no usable vendor identity. |
| **Probe aborted** | Red | The scanner's one-strike circuit breaker (`docs/operators-guide.md` §9.4) fired — a real anomalous response (timeout mid-exchange, malformed frame, connection reset), not "nothing happened." |
| — (em dash) | none | Not attempted — the corresponding `--enable-modbus`/`--enable-bacnet` flag was off, or (Modbus only) port 502 was never observed open on that host. |

A Modbus device that answers the identification request with a Modbus error response (raw state `aborted_error_response`) is also shown as **Probe aborted** on every surface, and triggers the abort caveat below.

**The "Probe aborted" state is deliberately distinct** from both "No response" and the
em-dash not-attempted state — mirroring the Phase 139 SNMPv3 `v3 failed → v2c` precedent
(§10.4) of never letting a real signal (the device may be fragile or misbehaving) look
identical to "nothing happened." A red "Probe aborted" badge is operationally useful: it
tells the consultant this specific device is worth a closer, more careful manual look
before any follow-up querying, rather than being dismissed as simply unreachable.

**Abort caveat.** When any row in the Hardware Inventory table carries a "Probe aborted"
Modbus or BACnet state, a persistent caveat sentence renders near the table in the HTML and
DOCX reports as a paragraph, not a hover-only tooltip (the PDF prints it too, because it prints the
hardware section expanded; see the note at the top of §10):

> "Modbus/BACnet probe aborted — error or anomalous response. The device returned an error
> response or a malformed frame, reset the connection, or timed out; QU.I.R.K. stopped probing
> this host after one request per its one-strike safety policy. Worth a closer manual look."

**Score impact: none.** Like all hardware fingerprinting signals (§10.2, §9.4 of
`docs/operators-guide.md`), Modbus and BACnet findings are advisory-only and never affect
the quantum-readiness score.

> **Client Conversation — Modbus / BACnet Columns:**
> "The Modbus and BACnet columns identify OT/ICS devices we found using their own
> industrial protocols, separate from the IT-facing SNMP column next to them. If you see a
> red 'Probe aborted' badge, that's a signal worth flagging to the operations team — it
> means the device gave an unexpected response to our brief, read-only identification
> probe (one request for Modbus; a Who-Is and up to two property reads for BACnet), which can indicate a fragile or already-stressed device. It doesn't mean anything
> was broken by the scan — QUIRK stops immediately on any anomaly and never retries — but
> it's worth a closer look."

### 10.7 Firmware CVE Advisory (Phase 142)

As of Phase 142, every fingerprinted hardware device whose vendor was identified (§10.1–§10.6) is additionally checked
against QUIRK's curated, NVD-cited firmware CVE catalog. This surfaces in the HTML/DOCX report and the PDF printed from it, the dashboard `/hardware` tab, and (since Phase 259) the dashboard Export PDF's Hardware PQC Advisory section, which shows the same CVEs cell as the CLI report (§10):

**HTML/DOCX report.** A CVEs column in the Hardware Inventory table lists the matched CVE
IDs for each device (a "N CVEs (confidence)" badge with clickable NVD detail links in HTML —
`https://nvd.nist.gov/vuln/detail/<CVE-ID>` — and the plain IDs in DOCX, whose caveat tells the
reader to verify each CVE at the NVD page, since DOCX cells are plain text), plus a section-level
advisory-only note. A separate staleness caveat paragraph appears with the table whenever the local CVE snapshot
has aged past its 30-day freshness window (`docs/configuration.md`), telling the reader the shown
CVE list may be outdated without blocking report generation.

**Dashboard `/hardware` tab.** A single-colour "N CVEs" badge (amber, the same hue for every
match count and severity, so it is not a severity signal) appears in a new CVEs column. Clicking/expanding the badge (a `Collapsible`) reveals each
matched CVE as a link to its NVD detail page plus the overall confidence label.

**Where the firmware version comes from (Phase 259).** A device's version is read from its SNMP `sysDescr`, from HTTP management page text, or from its SSH banner, and also from the Modbus or BACnet probe for OT devices. Reach is partial: Cisco IOS and Juniper Junos versions are read from `sysDescr`; FortiOS and PAN-OS versions are not read from SNMP (their `sysDescr` carries none and the vendor version OIDs are not queried); an SSH banner almost never carries the OS release, for any of these vendors. A device whose version is not read, or whose version cannot be parsed, or that sits on a different train from a single-range boundary that names one, matches no version-ranged catalog entry. When the lookup reached such an entry for the device's vendor and OS family but could not compare the device's version with it, the CVEs cell reads "version not compared with curated catalog" on the HTML, DOCX and Export PDF reports and the dashboard, not "no CVE match in curated catalog". A Junos device on a release line the multi-branch entry does not list is compared (it is not on an affected line) and reads "no CVE match in curated catalog". Neither text is evidence the firmware is unaffected. `docs/operators-guide.md` §9.5 has the per-vendor, per-surface table.

**Cisco IOS XE (Phase 262).** The catalog's two Cisco IOS entries were checked against the NVD for IOS XE coverage (2026-12-21). CVE-2017-12240: NVD lists no `cisco:ios_xe` vulnerable product, and the Cisco advisory names no IOS XE release, so no IOS XE entry was added. CVE-2016-6382: NVD lists 62 exact IOS XE versions (60 in the legacy 3.x.y numbering and 2 in the 16.x numbering) and no version ranges, so no range boundary could be written and no entry was added. Neither result says IOS XE is unaffected. Limit: IOS XE ISR 4000 and ASR 1000 devices report an IOSd version in 15.x through SNMP `sysDescr`, which is not the XE release number, so they read "version not compared with curated catalog" against any XE-numbered entry. Follow-up ledger rows: `261221-hw-cve-iosd-to-iosxe-release-mapping` and `261221-hw-cve-exact-version-membership`.

**Confidence vocabulary:**

| Confidence | Meaning |
|------------|---------|
| high | The device's parsed firmware version falls inside a curated CVE entry's documented affected-version range. |
| medium | Only a vendor+model match exists: the matching curated entry carries no version boundary. When an entry does carry an affected-version range and the device's firmware string is missing or cannot be parsed, that entry does not match at all, so QUIRK never guesses whether the specific firmware is affected. |
| *(no badge)* | Either the device's vendor is unidentified ("Unknown") or absent, so no lookup was made and every surface shows an em dash; or a lookup was made and the curated catalog has no matching entry for the vendor and model (or none matching the firmware). In the second case the HTML, DOCX and PDF cells and the dashboard CVEs cell read **"no CVE match in curated catalog"**, or **"version not compared with curated catalog"** when the lookup reached a version-ranged entry for the device but its version was not read or could not be compared with it (at least one entry could not be checked, and none matched). None of these cases means the device has no vulnerabilities, only that the curated catalog has no match. |

**Advisory-only — never a score or remediation-tier input.** Like every other hardware
fingerprinting signal in this guide, firmware CVE matches never affect the quantum-readiness
score or the CNSA 2.0 remediation tier (§10.2). They exist purely to give the consultant a
starting point for a deeper, out-of-band vulnerability conversation with the client.

> **Client Conversation — Firmware CVE Advisory:**
> "The CVE badge on a hardware device means we found a published vulnerability associated
> with that device's vendor/model — and, where we could parse the firmware version, its
> specific firmware range. This is informational, not a scored finding: it doesn't change your
> readiness score, and we deliberately don't guess when we can't confirm the exact firmware
> in range. Click through to the NVD link to read the official advisory and confirm
> applicability against your asset inventory before prioritizing remediation."

### 10.8 BACnet Vendor Name Resolution & CVE Coverage (Phase 147, decision D-147-02-A)

Phase 147 closed a real fix-or-defer call on BACnet CVE coverage: as of this phase,
**BACnet-identified devices whose vendor ID is in QUIRK's curated table now display a resolved vendor name and — where recognized — a
resolved product family, instead of a bare numeric ASHRAE vendor ID.** The project chose to
build the curated resolution layer rather than formally marking BACnet CVE correlation
out-of-scope.

**What changed.** Before this phase, a BACnet Who-Is/I-Am probe returned a raw numeric
vendor ID (e.g. `"5"`) and a raw model string (e.g. `"FX16"`) straight into the Hardware
Inventory's Vendor/Model columns, and those raw values could never match the curated firmware
CVE catalog's `("Johnson Controls", "Facility Explorer")` entry — so BACnet devices got zero
CVE correlation despite that entry existing specifically to cover this device family. As of
this phase, `quirk/scanner/bacnet_vendors.py` resolves the numeric vendor ID and raw model
string against a small curated table (e.g. vendor ID `5` → "Johnson Controls", model `FX16` →
product family "Facility Explorer") **before** the value ever reaches the firmware CVE
correlation step (§10.7). A recognized Johnson Controls FX16 field controller now surfaces a
real CVE advisory row (CVE-2017-16744, HIGH) in the same way any other fingerprinted device
does. The resolved names replace the headline vendor and model only when no earlier method (SSH banner, HTTP, SNMP, Modbus) had already identified the device.

**Curated, not exhaustive.** Today the table holds one vendor ID (`5` → Johnson Controls) and one model family (`FX16` → Facility Explorer). It covers only a small, individually-verified
subset of the ASHRAE/BACnet Committee's 1000+-entry vendor-ID registry (`bacnet.org/assigned-
vendor-ids/`) — the same curated-catalog philosophy already used by the firmware CVE table
(§10.7), the compliance framework mappings, and the QRAMM model catalog. **An unrecognized
vendor ID still displays as the raw numeric string exactly as before this phase** — there is
no behavior change or crash risk for the majority of BACnet vendor IDs QUIRK has not curated.
The raw, unresolved probe values are kept on the device record as the `bacnet_vendor` /
`bacnet_model` fields, independent of whether QUIRK's curated table recognized them.
The dashboard `/hardware` BACnet badge's hover text and the CBOM's `quirk:hw-bacnet-vendor` / `quirk:hw-bacnet-model` properties show them; the HTML and DOCX reports do not.

**Advisory-only, same as every other hardware signal.** Like every hardware fingerprinting
signal in this guide (§10.1–§10.7), BACnet vendor-name resolution and any resulting CVE
correlation are purely advisory — they never affect the quantum-readiness score or the CNSA
2.0 remediation tier (§10.2). The catalog is staleness-gated on a 365-day cadence (ASHRAE
vendor-ID assignments are append-only and essentially never change once issued, unlike CVE
data's 30-day cadence).

> **Client Conversation — BACnet Vendor Resolution:**
> "When we identify a BACnet building-automation device, we now resolve its numeric ASHRAE
> vendor ID to a real vendor name — for example, a Johnson Controls field controller shows up
> as 'Johnson Controls' rather than the number 5. Where we also recognize the specific product
> family, that can surface a real CVE advisory the same way any other hardware device does.
> This only covers a curated subset we've individually verified (today, one vendor), so an unrecognized
> device will still show its raw numeric ID — that's expected, not a scanning failure."

### 10.9 Last-Known-Good Current-State Projection (Phase 154)

As of Phase 154, the dashboard Hardware page shows each device's most recent **successful**
observation across all scans, not simply the most recent scan run. If a device's latest probe
fails — the device is offline, the port stopped responding, or the probe errored — that device
still appears with its previous, last-known-good vendor/model/tier data instead of vanishing from
the inventory or flipping to a spurious `Unknown` row.

**Last-known-good carry-forward is a fleet-wide behaviour only (Phase 262).** Phase 154 applied
it to every surface, so a report could show a device that a different scan found. Phase 262
keeps it for the fleet-wide Hardware page (§10.0) and removes it from per-scan surfaces. The
HTML/DOCX/PDF report, `/print`, Export PDF and the CBOMs use this scan's own newest successful
row for each device, and a device whose probe failed in this scan is absent from them rather
than filled in from an earlier scan.

**Migration caveat — legacy rows are hidden, never deleted.** Devices last scanned before this
release carry no `probe_status` value (the column did not exist yet, so those rows are `NULL`).
A `NULL` `probe_status` is treated the same as an explicit `failed` probe for the purposes of
"what counts as current state" — those legacy rows will not appear in any Hardware Inventory
surface until the device is scanned at least once more under this release. **Their history rows
are never deleted by this change** — only excluded from the current-state view; the retention
window described in `docs/configuration.md` (`hardware_history_retention_days`) is what
eventually removes old rows, on its own independent 180-day-default clock, not this
projection change. The purge runs when hardware rows are persisted (a full scan, a check-in, or a
sensor result the console ingests) and deletes only old rows of the devices that run probed, so a device that is never probed again
keeps its legacy rows.

**Not yet a report/dashboard column.** The underlying `match_confidence` and `probe_status`
values (see `docs/operators-guide.md` §9.6) that drive this projection are not yet surfaced as
their own report or dashboard columns — that is deferred to a later release. Operators should
not expect to find a `match_confidence` or `probe_status` column on the Hardware Inventory
table today; the values exist in the data model and drive which row is shown, but are not
independently rendered yet.

> **Client Conversation — Last-Known-Good Hardware Data:**
> "If a device shown in the hardware inventory was offline or unreachable during the most
> recent scan, we still show you its last confirmed vendor, model, and remediation tier rather
> than dropping it from the report or the dashboard. That means a temporarily-down device
> won't silently disappear from your inventory — but it also means the data shown for that
> device may be from an earlier scan, not today's. If a device you expect to see is entirely
> missing, it likely predates this release and simply needs one more scan to reappear."

### 10.10 Recent Lifecycle Changes (Phase 156)

As of Phase 156, HTML, PDF, and DOCX reports (and the dashboard `/hardware` and `/compare`
pages — see `docs/operators-guide.md` §9.8) include a **Recent Lifecycle Changes** section
surfacing the drift events Phase 155's reconciliation engine (`docs/operators-guide.md` §9.7) persists to
`hardware_drift_events`.

**Per-scan scope (Phase 262).** In a scan's report this section does not read the persisted
`hardware_drift_events`. It applies the same change rules to that scan's own rows for each of its
devices, dated at each device's own newest `scanned_at` in the scan, so no old value can come from
another scan or engagement (§10.0). A device this scan recorded only once has nothing to compare
against in the report. The dashboard Hardware page heads the persisted, cross-scan content
"Fleet-wide recent lifecycle changes", and the Compare page heads its block "Fleet-wide hardware
changes between these two scans' dates"; both cover all scans.

**Structurally separate from the current-state inventory.** This section is deliberately not a
column added to the Hardware Inventory table described in §10.1–§10.9 above. The inventory table
answers "what does the device look like right now" (a point-in-time snapshot, subject to §10.9's
last-known-good projection); the Recent Lifecycle Changes section answers "what changed since
last scan" — a different question with a different shape (a list of transitions, not a list of
current values). Keeping them structurally separate avoids conflating "current state" with
"history of change" in a single table.

**The four event types**, with their exact display labels:

| Event type | Display label |
|------------|----------------|
| `tier_crossing` | Tier crossing |
| `upstream_mitigated_change` | Bridge mitigation change |
| `cve_delta` | CVE correlation change |
| `eol_state_change` | EOL/EOS state change |

**Direction vocabulary.** Every event carries one of three direction labels — **Improved**,
**Worsened**, or **Changed**. This vocabulary is derived from the CNSA 2.0 tier ordering (`docs/operators-guide.md` §9.2),
not from a severity ranking: a tier crossing from Tier 2 to Tier 1 is "Worsened" because Tier 1
is the most urgent remediation tier (Tier 3 is already PQC-capable), independent of any finding-severity concept used elsewhere in
this report. Event types with no inherent better/worse direction (a bridge mitigation change,
a CVE-delta, an EOL-state change) always render as "Changed."

**No severity, no score contribution.** This section carries no `severity` field at all — it is
not part of the readiness score in any form. Every rendering of this section, in every format,
carries this verbatim caption:

> Advisory — hardware lifecycle changes do not affect the readiness score.

This caption appears unconditionally in the HTML, PDF, and DOCX renderings whenever the section
has at least one event to show — it is never hidden behind a collapsed disclosure or omitted
from any format. This mirrors §10.2's existing advisory-only framing for hardware findings in
general: the Recent Lifecycle Changes section is that same advisory boundary applied to
*changes* in hardware state rather than to hardware state itself.

**A first-ever scan has no lifecycle content by construction.** A device's very first scan has
nothing to diff against, so it produces zero drift events and the section reflects that
correctly — this is expected behavior, not a missing-data defect. See
`docs/operators-guide.md` §9.8 for how the dashboard distinguishes this "no prior scan" state
from the "prior scan exists but nothing changed" state.

> **Client Conversation — Recent Lifecycle Changes:**
> "This section shows you what changed about your hardware devices since the last scan — a tier
> shift, a newly-relevant CVE, a bridge-mitigation status change, or an EOL/EOS status change.
> It's separate from the main hardware inventory table above it, which shows the current state
> of each device. Like every other hardware signal in this report, it's advisory only — it
> doesn't move the readiness score. And if you're looking at a brand-new device's first-ever
> scan, you won't see anything here yet, because there's nothing to compare it against."

### 10.11 EOL/Tier Forecast (Phase 157)

As of Phase 157, HTML, DOCX, and the CLI/markdown executive summary each carry an **EOL/Tier
Forecast** subsection — a forward-looking projection of which fingerprinted devices
are projected to reach end-of-life, with each window broken down by the devices' current CNSA 2.0 tier, based solely on
vendor-published lifecycle dates in the curated EOL/EOS catalog (`hardware_eol.py`).

**Forward-looking, not historical.** This is the complement to §10.10's Recent Lifecycle
Changes section: that section answers "what already changed since last scan," while the
EOL/Tier Forecast answers "what is projected to change from today onward (buckets run from 0-3 months out
to 12+ months), assuming no remediation." The two sections are visually and structurally distinct — the forecast renders
as narrative sentences bucketed by time window (see below), never as a table, so it can never
be visually confused with the drift changes list.

**Renders independently of drift events.** A scan that produces zero drift events (for example,
a device's very first scan) can still show a populated EOL/Tier Forecast, because the forecast
is derived from the current fingerprinted device set and the EOL catalog, not from the
drift-reconciliation engine. Conversely, the forecast is entirely absent (no orphan heading in
any format) when no fingerprinted device carries a known EOL date — see "When the section is
absent" below.

**How to read a bucket sentence.** The forecast groups devices into five time windows relative
to render time: `already passed`, `0-3 months`, `3-6 months`, `6-12 months`, and `12+ months`.
Every non-empty bucket produces one sentence stating the device count in that window and its
CNSA 2.0 tier breakdown (Tier 1 / Tier 2 / Tier 3 / Tier N/A), and every sentence cites the EOL
catalog's `last_verified` date inline — never a bare, unsourced count.

**Why the language is hedged.** Every future-window sentence uses hedged phrasing ("are projected to" /
"is projected to"), and no sentence uses an unqualified "will"; the `already passed` sentence states
that the vendor-published date has passed. The underlying EOL/EOS dates come from a
curated, periodically re-verified vendor catalog (`hardware_eol.py`) — not a live feed —
so, consistent with the forecast's advisory-only framing, it can only ever state a projection
sourced to a dated snapshot, not a guarantee.

**Retention reconciliation — the forecast is forward-only and reads no drift history.** The
EOL/Tier Forecast is derived entirely from each device's *current* end-of-life date and
remediation tier; it never reads a row from `hardware_drift_events`. Because of this, the
`scan.hardware_drift_event_retention_days` retention window (see `docs/configuration.md`) places
**no limit whatsoever** on what the forecast can cover — the two features share no data path,
and no forecast statement ever depends on a period the drift-event retention sweep may have
already purged. This is a reader-facing guarantee, not an internal implementation detail: even
on an engagement running with an aggressively short drift-event retention window, the
forecast is exactly as complete as it would be with unlimited retention.

**When the section is absent.** No device in the report's hardware inventory has a resolved vendor
end-of-life date. That inventory is each device's most recent successful observation on record
(§10.9), not only the devices this run probed. Either the curated catalog has no entry for that
vendor/model, or the devices were not
fingerprinted deeply enough to resolve one. Absence means "no EOL data available", never "no
EOL risk" — an absent forecast section is not evidence that a client's fleet is safe from
upcoming end-of-life exposure. The section is also left out, with a logged warning, if the
hardware rows cannot be read or the forecast cannot be built.

**Advisory only — not a score input.** Every rendering carries an advisory qualifier. HTML and
DOCX print `Advisory only — not included in the readiness score.` (the CLI executive summary
words it `Advisory only — not included in readiness score.`). The forecast reads no
score value at all, is never assigned a severity, and never appears in the findings list — it
renders only precomputed bucket sentences.

**Stale-catalog qualifier.** If the underlying EOL/EOS catalog (`hardware_eol.py`, 365-day
staleness cadence) has not been re-verified within its review window, every rendering of the forecast adds one further qualifier line naming the
catalog's `last_verified` date, so a consultant can immediately see whether the projection is
resting on current data.

**Where it renders:**

| Format | Location |
|--------|----------|
| HTML/PDF | `<h3>EOL/Tier Forecast</h3>` subsection, positioned after (not inside) the Recent Lifecycle Changes section |
| DOCX | Heading level 3 ("EOL/Tier Forecast"), one level below the drift section's level-2 heading; it follows the drift table when the run has drift events, and the Hardware PQC Advisory section otherwise |
| CLI/markdown | `### EOL/Tier Forecast`, a new sibling subsection under Strategic Recommendations, distinct from `### Hardware PQC Advisory` — the CLI report has no separate lifecycle-drift section |

> **Client Conversation — EOL/Tier Forecast:**
> "This section looks ahead, not back — it's a projection of which of your devices are
> expected to hit end-of-life, and which CNSA 2.0 tier each of those devices is in today, based on the vendor's own
> published lifecycle dates. It's separate from the 'what already changed' section above it, and
> like every hardware signal in this report, it's advisory only — it doesn't move your readiness
> score. If the underlying vendor catalog hasn't been re-checked recently, we'll flag that too,
> so you know how fresh the projection is."

### 10.12 Partial Re-Probe Banner (Check-in Scans, Phase 159)

As of Phase 159 (HWLC-13), every rendered report displays a **Partial re-probe** banner whenever
any device or drift row it is showing came from a `--check-in` run (see
`docs/operators-guide.md` §9.9) rather than a full scan. The banner text is locked verbatim
across every report format. The dashboard does not show the banner: a check-in drift event gets a
short "Partial re-probe" badge (the full text is its tooltip), and each `/hardware` device row
that came from a check-in carries a neutral **Check-in** badge next to its Host:Port, whose tooltip
is the banner text below. The report banner:

> Partial re-probe — check-in scan; not a full assessment.

**What triggers it.** The banner appears whenever any displayed `HardwareDevice` row or
`hardware_drift_events` row carries `is_partial_scan=True` — i.e. it was written by a
`--check-in` run. A report built entirely from full-scan data never shows the banner.

**Where it appears:**

| Format | Location |
|--------|----------|
| HTML/PDF | Hardware PQC Advisory (device) section, and independently the Recent Lifecycle Changes (drift) section — each gated on its own section's data, so either section alone still shows the banner if it has check-in-sourced rows |
| DOCX | Hardware PQC Advisory table and Recent Lifecycle Changes section, same independent per-section gating as HTML/PDF |
| CLI/markdown | Inside the existing `### Hardware PQC Advisory` block of the executive summary — the CLI report has no drift-section rendering to extend (Phase 156 D-12), so the banner appears once, alongside the device advisory |

**How to read it.** The banner means some displayed hardware rows or drift events were written by
a check-in re-probe of already-known devices, not by a discovery pass. A check-in run writes no
report and no score, so every report comes from a full scan.

**Per-scan reports carry only full-scan observations (Phase 262).** A check-in row carries its own
run id and belongs to no scan's report, so it no longer appears in a per-scan report as a
carried-forward row. The Partial re-probe banner and the **Check-in** badge therefore apply to the
fleet-wide views (the Hardware page and the drift feeds, §10.0), where check-in rows are shown.
The check-in command's own summary states that it re-probes the whole fleet, not one scan's
devices. The quantum-readiness score and every non-hardware section, Key Reuse (§21) included,
come from the full scan that wrote the report.

**`/compare`'s hardware-drift list still includes check-in-sourced events — badged, not
hidden.** By design (D-159-I), a drift event written by a check-in run appears in
`GET /api/hardware/drift` and the `CompareResponse.hardware_drift` block exactly like any
full-scan-sourced drift event, carrying an additive `is_partial_scan: true` field so the
dashboard can badge its provenance rather than filtering it out of the "what changed" history.

**The readiness-score comparison never includes check-in runs at all.** `/trends` and
`/compare`'s score/subscore diffs are structurally immune to check-in data — a check-in run
never writes a scored scan row, so it is never selectable as a comparison endpoint and never
appears in a trend timeline. This is a structural guarantee (regression-tested), not a runtime
filter: there is no scored artifact for a check-in run to be filtered out of in the first place.

> **Client Conversation — Partial Re-Probe Banner:**
> "You'll sometimes see a banner on the hardware section that says 'partial re-probe.' That means
> some of the hardware rows come from a quick, low-cost check-in we ran against devices we'd already
> fingerprinted, rather than from the full scan behind this report, for example because that scan could
> not reach those devices. Your readiness score and your findings come from the full scan.
> Check-ins are a way to keep an eye on drift between full engagements without re-running the
> whole thing."

---

### 10.13 Vendor PQC Status Trends (Phase 161)

As of Phase 161, HTML, DOCX, and the CLI/markdown technical report each carry a **Vendor PQC
Status Trends** section, and the dashboard `/hardware` page shows the same content below Recent
Lifecycle Changes. It surfaces the catalog-level vendor trend events Phase 160's reconciliation
persists to `vendor_pqc_trend_events`.

**Vendor-scoped, not device-scoped.** This is the key distinction from §10.10. Recent Lifecycle
Changes answers "what changed on *this device*"; Vendor PQC Status Trends answers "what changed
about *this vendor's posture across your fleet*" — for example, a vendor going from zero of three
observed models advertising PQC support to one of three. Because a row describes a vendor rather
than an endpoint, it carries **no host, no port, no direction, and no severity**, which is why the
table has four columns where the drift table has five.

**The four columns:**

| Column | Meaning |
|---|---|
| **Vendor** | The vendor whose fleet-wide posture changed. |
| **Change** | The event type. Currently one value, displayed as "PQC status change". |
| **Transition** | The old and new fleet-wide values, rendered `old → new` (`old -> new` in the CLI technical report). An em-dash (—) on either side means that side had no recorded value. |
| **Detected** | When the device observation that confirmed the change was scanned (`detected_at`). The reconciliation engine's own `confirmed_at` time is not shown. |

**Never affects the readiness score.** Every rendering of this section carries the caption
verbatim:

> Advisory — vendor PQC status trends do not affect the readiness score.

This is not merely a convention. The isolation is machine-enforced: `tests/test_cve_score_guard.py`
asserts that the six modules it lists — the CLI, HTML and DOCX renderers, the reconciliation
engine (`hardware_drift.py`), `models_util.py` and the dashboard route — never reference
`SCORE_WEIGHTS` or import the scoring engine, and that no `SCORE_WEIGHTS` key contains vendor-trend
vocabulary. `quirk/reports/writer.py`, which loads the rows for the reports, is not on that list:
it also computes the score, so it imports the scoring engine. The guard strips `#`-comment-only
lines before searching, so a comment line naming `SCORE_WEIGHTS` does not count.

**Report scope (Phase 262).** The table has no run column, so a report cannot scope it to the run
directly. Instead the reports filter the events to vendors present in this scan's own devices,
before applying the newest-50 limit. The dashboard Hardware page shows the unfiltered feed under
"Fleet-wide vendor PQC status trends".

**When the section is absent.** The reports read `vendor_pqc_trend_events` from the whole database
and keep the events for this scan's vendors. So the HTML, DOCX and CLI report render no heading
and no empty table when the database holds no vendor trend events for any vendor in this scan. A
run that recorded no events of its own still shows the section if an earlier run in the same
database recorded events for one of this scan's vendors. Once the `/hardware` page has loaded, the dashboard shows the section card; with no events
it shows a "No vendor PQC status trends recorded" empty state instead of rows, and if the card's
own request fails it shows the error instead. In the reports the section is gated independently
of §10.10 and §10.11, so a scan with zero device drift events and no EOL forecast can still show
populated vendor trends, and vice versa.

**How to explain it to a client:**

> "This part tracks your *vendors*, not your devices. If Cisco starts shipping post-quantum support
> across the models you actually run, that shows up here as a trend, even though nothing about any
> individual box on your network changed. It's context for planning — which vendors are moving and
> which aren't — so it deliberately doesn't move your score."

---

## 11. Dashboard Sidebar Scan-Date Badge (Phase 143)

As of Phase 143, the dashboard sidebar carries a persistent scan-date badge — a small
`role="status"` row rendered directly below the scan selector — showing the recency of the
most recent scan on **every** dashboard view, including the collapsed icon-only sidebar
(it is never gated on scan count or viewport width, unlike the scan selector above it, which
appears only when more than one scan exists, and only in the expanded `lg`+ sidebar).

| State | Rendering |
|-------|-----------|
| At least one completed scan exists | `Latest scan: {date} {time}` for the newest complete session, or `Viewing scan: {date} {time}` when you picked a scan in the selector (`Viewing scan: loading date` while the list is refetched to find it, then `Viewing scan: date unavailable` if that scan is not in the list). Expanded sidebar. Collapsed (`<lg`) sidebar shows a calendar icon with the same text in a hover tooltip. |
| No scan has ever been run | `No scan yet` placeholder text (plain text in the badge row; it does not use the `EmptyStateCard` component other pages use for empty states). |
| The scan list could not be loaded | `Scan list could not be loaded` in red with a crossed-calendar icon; the hover tooltip adds "Open another page or reload to retry." If an earlier load succeeded, the date line from that list stays below the red line (and at the end of the tooltip). |

The badge sources data from the shared `useScanList()` hook (one `/api/scans` fetch, refreshed on page change) — no new API endpoint was added.
It exists purely to give an operator a quick "is this data current?" answer without navigating
into the scan history page.

> **Client Conversation — Scan-Date Badge:**
> "The date in the sidebar names the scan you are looking at: 'Latest scan' when it is the newest
> one, 'Viewing scan' when you picked an older one from the scan history —
> useful when reviewing a report days or weeks after the scan actually ran, or when
> multiple people share the same QUIRK instance."

**Scanner Status category (Executive page).** When a scan finished with partial failures, the
Executive page's Scanner Status card lists each scanner with its status badge and a category. The category
is written in plain words (for example "credentials rejected" or "a required tool is not installed on
the sensor") and wraps inside its cell instead of running into the detail text. Hover it to see the raw
category token the server recorded.

---

---

## 12. Discovery Liveness Pre-Pass Rows (Phase 145)

As of Phase 145 (DISC-03), a discovery scan can include two new `scan_error_category`
values that do not represent scan failures — they are the byproduct of a cheap
liveness pre-pass that runs ahead of the full port sweep on each nmap-discovery batch it actually
sweeps (a batch, or a whole discovery result, reused from cache on a resumed run gets no pre-pass)
(see `docs/operators-guide.md` §10 for the full mechanism). Both appear as
`CryptoEndpoint` rows with `protocol="ADVISORY"`. They describe normal outcomes, not
failures, so neither becomes a finding on any surface and neither counts as a scan error: a
sparse range with many unresponsive hosts scores the same as a dense range with the same
services. They are disclosed instead: `liveness_skip` rows in the "Hosts undetermined" count and
its breakdown (§13), and a `privilege_fallback` row as the line "Liveness pre-pass ran as a TCP
connect sweep: no raw-socket privilege" beside that count in the executive markdown, HTML and
DOCX reports. `liveness_skip` rows still count toward the probe-error rate behind the confidence
rating's high error-rate ceiling (§17), so a range where most hosts did not answer can still read
LOW confidence; a `privilege_fallback` row does not.

| `scan_error_category` | Cardinality | `host` value | `port` | Meaning |
|------------------------|-------------|--------------|--------|---------|
| `liveness_skip` | One row per non-responsive host | The real host address | `0` | The host did not answer the TCP-based liveness probe on any of the sweep's ports and was excluded from the port sweep. This is a normal outcome for a sparse range — not a scan failure — and does not mark the discovery stage as partially failed. |
| `privilege_fallback` | At most one row per scan | `"liveness-prepass"` (a sentinel, not a real host) | `0` | The scanning process could not confirm raw-socket privilege, so nmap's SYN-ping probe may have silently degraded to a slower TCP connect probe. Results remain valid; this row only discloses that the pre-pass ran without the intended privilege level. Absent when the scan ran as root/`sudo`. |

They do not follow the `missing_extra` convention either. A `missing_extra` row becomes a
`coverage_gap` advisory that the HTML report lists under Coverage Gaps; a liveness row appears
in no findings table, only in the disclosure described above.

> **Client Conversation — Liveness Pre-Pass Rows:**
> "Before we sweep a range of addresses for open ports, we run a much cheaper check to
> see which addresses actually respond at all — that saves a lot of time on large,
> sparse ranges where most addresses are unused. Any address that didn't respond shows
> up here as a `liveness_skip` row, which just means 'nothing home,' not a scan
> failure. If you also see a single `privilege_fallback` row, that just means the scan
> process didn't have elevated privileges when it ran, so that pre-check step used a
> slightly slower method — your results are still complete and valid either way."

See §13 below for the aggregate "Hosts undetermined" count that these per-host rows
feed into the executive summary.

## 12a. The `sslyze_fallback` field and sslyze API error rows (5.30)

TLS, email and broker endpoints carry an `sslyze_fallback` field recording why sslyze did not
produce the row. `NULL` (absent) means sslyze produced it. Otherwise the endpoint was scanned by the
built-in check and the value says why:

| `sslyze_fallback` | Meaning |
|-------------------|---------|
| `api_error` | sslyze raised an internal error (a programming or version mismatch). The scan also prints one WARNING per scanner family. Reinstall `quirk-scanner` or report it. |
| `error` | sslyze returned no usable result for the endpoint. |
| `no_connectivity` | sslyze could not connect or complete the handshake. Common on non-TLS service ports and, on the sslyze 6.x line, on post-quantum-only endpoints. |
| `unavailable` | sslyze is not importable in this environment. |
| `no_sslyze_slot` | No sslyze worker was free for this port (stalling hosts hold them, or, for a mail port, the host's other ports kept its workers busy for the whole wait), so sslyze never ran for it. A Kafka or RabbitMQ port that listens gets an error row (`scan_error` "TLS not assessed ...", category `scanner_error`) that scores nothing, like the sslyze API error row; a Redis TLS row keeps its handshake fields and the marker says its cipher suites were not enumerated. |
| `sslyze_timeout` | The sslyze run for this port started and did not finish within its deadline. It is not a closed port: nothing is known about the server. Rows are as for `no_sslyze_slot`; a mail row also carries what the built-in check found. |
| `not_conclusive` | sslyze connected, but no TLS 1.2 or 1.3 command ended conclusively and no cipher suite was accepted, as when a mail server limits connections and refuses every probe. The built-in check ran instead, so the row has no cipher-suite verdict. If that check was refused too (an SMTP 4xx greeting, an IMAP BYE, a POP3 -ERR, or a close before the greeting) the row carries the blocker `NOT_ANSWERED` and counts as an unanswered probe, like a timeout: no score charge, no finding, no closure. Email only. |

Two related values sit in `tls_blocker_reason` and are described in section 5.3: `NOT_ANSWERED` (the mail server accepted the connection and did not greet, as under a connection limit) and `NOT_ASSESSED` (no worker was free for the built-in check either, so the port was never contacted). Both read like an unanswered probe: no score charge, no finding, no closure.

A broker endpoint (Kafka, RabbitMQ) whose sslyze call hit an `api_error` is reported as an error
row with `scan_error` `sslyze API error: <ExceptionClass>` and `scan_error_category` `scanner_error`
(Phase 247; earlier 5.30 builds wrote `exception`), rather than being dropped. It counts as an ordinary errored probe for confidence, but it does not
change the readiness score: it is left out of the scan-error count, the assessable-endpoint count
and the data-in-motion assessed check, as if the endpoint had been dropped as before 5.30. Other broker
failures (such as a refused connection) behave as before. When such a row is the only record for
an explicit broker target, that target's coverage outcome is `scanner_error`, and if every explicit
target ends that way the broker phase is skipped with reason `scanner-error` (§22), not
`unexpected-response`: QUIRK's dependency failed, not the broker.

**One rule for a broken sslyze (Phase 247).** An installed-but-broken sslyze reads one way per
scanner. TLS and email fall back to the standard library, mark the rows `sslyze_fallback=api_error`
and raise no probe error. Broker Kafka-TLS and AMQPS have no fallback, so a broker port that is
listening gets a `scanner_error` row, which counts once in the probe-error rate and in Trends; a port
that is not listening gets no sslyze row. A genuinely absent sslyze still reads `missing-extra`.

On sslyze 7 the TLS row's capabilities also hold `supported_groups` (classical curves, FFDHE and
post-quantum hybrids such as `X25519MLKEM768`). It is stored evidence only and does not change the
score in 5.30.

---

## 13. Undetermined-Host Disclosure (Phase 146)

As of Phase 146 (DISC-07), four report surfaces — the CLI markdown executive summary,
the HTML report, the DOCX report, and the end-of-scan terminal summary table — each disclose
one combined **"Hosts undetermined"** count (the markdown and DOCX label it "Hosts undetermined
(unreachable/filtered)"). This is the sum of
two `scan_error_category` values recorded against port-0 `CryptoEndpoint` rows:

- `discovery_exception` — a discovery batch raised an exception during the port sweep
  (Phase 144). This is intentionally a distinct category from the generic `exception`
  value used elsewhere in the scanner for unrelated stage crashes (TLS, SSH, JWT, and so
  on) — those never count toward "hosts undetermined" (CR-01). Each failed batch writes one
  `discovery_exception` row, so it adds one to the count however many addresses it covered.
- `liveness_skip` — a host did not respond to the liveness pre-pass and was excluded
  from the sweep entirely (Phase 145, see §12 above).

All four surfaces read this count (and, where space allows, its `discovery_exception`/
`liveness_skip` breakdown) from one shared field —
`ExecContent.undetermined_hosts_count` / `.undetermined_hosts_breakdown` — computed once
in `quirk/reports/writer.py` and never recomputed per-renderer. In the CLI markdown
executive summary it appears as a bullet in the "Discovery and Coverage" section; in the
HTML report as a `meta-table` row (with the breakdown shown when non-empty); in the DOCX
report as an Executive Summary paragraph; and in the terminal summary table as a "Hosts
undetermined" row directly beneath "Hosts scanned". The dashboard, including its `/print` page
and the Export PDF printed from it, does not show this count.

**The privilege-fallback line.** When the liveness pre-pass ran without raw-socket privilege (a
`privilege_fallback` row, §12), the executive markdown (a bullet in "Discovery and Coverage"), the
HTML report (a "Liveness pre-pass" row) and the DOCX report print "Liveness pre-pass ran as a TCP
connect sweep: no raw-socket privilege" beside the count. It is not part of the count or its
breakdown, and it appears even when the count is zero. The terminal summary table and the
dashboard do not show it.

**This count is not a scan-health signal.** A high `liveness_skip` count is a normal,
expected outcome on a sparse or segmented range — most addresses in a large CIDR often
simply have nothing listening — and is unrelated to whether the discovery stage's
`ScanCheckpoint` recorded a partial failure. Only the `discovery_exception` portion of
the breakdown indicates something the discovery batch loop could not complete; even
then, a non-zero `discovery_exception` count does not by itself mean the overall scan
failed, since a single batch's exception is isolated from the batches around it.

> **Client Conversation — Undetermined Hosts:**
> "This report counts the addresses in the scanned range that never answered our liveness
> check, plus any sweep batch that hit an internal error (a failed batch counts once, however
> many addresses it covered). On a large, mostly-empty range the unanswered addresses are
> usually the biggest contributor, and that's completely expected — it doesn't mean anything
> went wrong with the scan, it just means those addresses have nothing running on them (or are
> filtered from reaching us at all)."

### Dashboard discovery batch sub-line

While a scan is in the discovery stage, the dashboard's job page renders a muted
sub-line beneath the stage progress bar reading "Batch N of M — X hosts checked". It
appears only once the first discovery batch has completed (so there is never a "batch 1
of ?" state) and disappears entirely once the job advances past the discovery stage. See
`docs/operators-guide.md` §11 for the underlying batch-progress mechanism.

---

## 14. OpenAPI Spec-Parsing Error Previews (Phase 172, SAFE-03)

If `--openapi-spec` (used with `--fuzz` or passive OpenAPI analysis) points at a spec URL
that is rejected by scope enforcement or the SSRF guard (or at a local spec file that does not
exist), the raised error includes a short preview of the URL rather than the full raw value.
As of Phase 172, that preview
is a genuine redaction, not a truncation: userinfo (`user:pass@`), the query string, and
the fragment are stripped before the preview is built. Scheme, host, and a truncated
path are kept.

When the spec download itself fails, the error names the exception type, the HTTP status when there is one, and the redacted URL preview.
A spec that downloads but fails to parse gets an error with no URL in it at all. As a general
practice, keep credentials out of spec URLs.

Keeping the host is deliberate: the host in the preview is the value the operator supplied on
the command line or in config, and removing it would make the error message useless for
diagnosing which target the scan was pointed at.

> **Client Conversation — Spec-Parsing Error Previews:**
> "If a scan refuses the OpenAPI spec URL you gave it — say it points outside the scan scope —
> the error message we log shows the host you gave us, so you can tell at a glance which target
> it was, and any username, password, or token embedded in that URL is stripped from that
> message."

---

## 15. Session-Over-Session Trends (Phase 178, IDENT-02)

The `/api/trends` endpoint (`quirk/intelligence/trends.py::compute_trend_report`) compares the
two most recent distinct scan sessions and reports which findings are new, which are resolved,
and — as of Phase 178 — which changed severity without opening or closing. See
`docs/intelligence-schema.md` §TrendReport for the full field table.

**Phase 178 matched findings on `(host, port, protocol)`, not on severity.** That endpoint-level
key is historical: 5.29 replaced it for counting (see "Finding-level counts" below), and 5.30 added
an instance qualifier to it. Before Phase 178 the match
key also included severity, and a filter dropped every row whose severity was `NULL` before the
comparison ever ran. Severity is populated only by some scanners and connectors (for example the
cloud, database and Vault connectors and the JWT, SAML, S/MIME, AD CS, code-signing, broker,
OpenAPI and REST-fuzz scanners), not by the TLS, SSH and HTTP scanners that produce most endpoint
rows — so on a typical scan database the large majority of endpoint rows carry no severity at all, and that filter
emptied both sides of the comparison for those rows: a scan whose rows all lacked severity reported 0 new / 0 resolved
findings regardless of what actually changed. Phase 178 removed the filter and dropped severity
from the key, so the delta now reflects real endpoint-level movement.

**Severity transitions are their own list, not a hidden double-count.** Because severity is no
longer part of the match key, an endpoint whose finding goes from HIGH to MEDIUM between two scans
is no longer reported as "1 resolved + 1 new" (which would misrepresent a partial fix as an
unrelated pair of events). Instead it appears once, in `severity_transitions`, as an entry naming
the endpoint's previous and current severity. Read a `HIGH -> MEDIUM` transition entry as *partial
remediation at that endpoint* — the underlying issue was not fully closed, but its severity
dropped. An endpoint in `severity_transitions` is excluded from the new/resolved sample lists for
that scan — it did not appear or disappear, it changed.

**The high/medium/low bucket counts can legitimately read zero while `new_total`/`resolved_total`
are non-zero.** `new_high`, `new_medium`, `new_low` (and their `resolved_*` counterparts) are
severity-bucketed and are honestly zero when every underlying row has no severity — which is the
normal case for rows from the TLS, SSH and HTTP scanners. `new_total` and `resolved_total` are the
severity-agnostic counts (`len(new_keys)` / `len(resolved_keys)`) and are the signal to read when
the bucket counts are zero: a report showing `new_total: 4` with all-zero severity buckets is the
report honestly telling you 4 endpoints changed, but it does not know their severity — not an
error and not a sign the trend engine is broken.

**A related, bounded gap:** the console's live view and this report can still word one shared
detection condition differently for the same underlying issue (the expired-certificate finding).
That divergence is measured and bounded — not silently reconciled — in
`docs/reviews/178-derivation-path-divergence.md` (D-178-A). It does not affect finding identity or
the trend counts described above; it affects only the wording (title and description) a consultant
sees on each surface.

**Finding-level counts (5.29, Phase 237, COUNT-02).** The endpoint-level matching described above
is superseded for counting. The trend delta now derives findings once per scan, the same way the
Findings page does, and keys each finding by host, port and canonical finding title. A severity
change on an unchanged finding is one severity transition, not a new plus a resolved. A
certificate-expiry day count in a title is not churn: the key uses the canonical title, so the same
certificate drifting from 41 to 40 days to expiry is neither new nor resolved. A finding with no
protocol serialises with a null protocol and a `title`. `new_total` and `resolved_total` therefore count
findings, not endpoints, and a scan that errored on a host contributes no phantom resolved findings
for it.

**Several findings on one endpoint (5.30, Phase 245, COUNT-08).** Two kinds of finding can repeat on
one host, port and title: the findings for each key a JWKS URL publishes, and the weak-certificate
findings for each certificate in one SAML metadata document. These carry an `instance`: for a JWKS
key, the first 16 hex characters of a SHA-256 digest of the key material (key ID, key type,
algorithm, modulus or curve point, and key size; the raw key material never appears); for a SAML
certificate, its serial number. The digest leaves out the host, which is already part of the key,
and the JWKS location that answered, so a key fetched through the base path on one scan and
through OIDC discovery on the next stays the same finding. The key is then host, port, canonical title
and instance, so three weak keys on one JWKS URL are three findings in Trends, Compare and notify,
matching Scan History and the report, and publishing a fourth weak key reports exactly one new
finding. Every other finding has no instance and keys exactly as before, as does a SAML certificate
row that recorded no serial. Scans stored before 5.30 do not churn: findings are derived again from
the stored endpoints on every read, so both sides of a comparison carry the instance. The trend
sample entries do not show the instance, so two such findings can appear as two entries with the same
host, port and title. Compare's Added and Removed entries do show it: a finding with an instance
carries an "Instance:" line, so two findings on one URL that differ only by instance appear as two
distinguishable rows.

**Scan-error counts and the category split.** The scan-error figure is a net count of error rows
that weighs outages. The categories `missing_extra`, `missing_binary`, `internal_target_refused`
and (5.30) `coverage_gap` and `privilege_fallback` stay advisory: they describe your environment and
never count. `targets_unreachable`, `auth_failed`,
`missing_credentials`, (5.29) `unexpected_response` and (5.30) `scanner_error` count as scan-error regressions. A connector that failed against all of
its targets ("4 of 4 targets unreachable") counts as N failed targets, so a full JWT, SAML or DNSSEC
outage reads as N, not 1. Database, Kubernetes and cloud connectors also forward their in-band
error rows, which count too, so a full outage there can read up to 2N. A broker failure is the exception
(Phase 247): its per-target row carries the failure and the connector advisory is discounted by the
matched rows, so it counts once. Broker sessions written before Phase 247 may move once across the fix.
`invalid_input` (a configuration refusal, see `invalid-config` in §22) is advisory-only and never counts.
A connector error row that
carries no category is treated as a failure, and the Executive page's Skipped badge shows it as
Failed rather than dropping it.

**Scan History, Compare and the timeline show the same numbers as the Findings page.** The High,
Medium and Low counts on Scan History and on the trend timeline are counts of derived findings
(Critical and High together read as High), not endpoint rows. For scans recorded before 5.29 these
numbers move, and for cloud scans they sometimes go down. The
report and the dashboard now derive the same findings, with the same titles and severities, so for a scan
scored with the default calibration the counts agree on every severity, Medium and Low included. A scan
recorded before this release is re-derived from its stored rows, so its counts can differ from the report
you downloaded at the time. Compare's Added and Removed tables carry **Finding** and
**Port** columns, so each row names the finding rather than only a host.

**Compare's Endpoints tab lists a host as changed only when both scans saw the same service and got
different answers (5.34.1).** It compares the TLS version, cipher suite and certificate key algorithm for
each host, port and protocol, and the reason names the port, for example `port 443: tls_version changed`.
A port that spoke TLS in one scan and only plaintext in the other reads `TLS in one scan, plaintext in the
other`, and so does a mail server that stopped offering STARTTLS. A failed handshake, a value one scan did not get, or a port only one scan covered is not listed,
because it says nothing about a change. The cipher suite and key algorithm are compared only when both
scans read them the same way, because QUIRK's fallback TLS check reports them differently from its main one. Earlier releases compared one row per host, so a scan with
`--fuzz` against one without could list TLS and certificate changes that had not happened.

**Running and Incomplete scans (D-24).** Scan History marks a scan that has not finished and
withholds its score and counts (shown as a dash) until it completes. Only a dashboard job can show
**Running**, because only a dashboard scan has a job row. An in-progress CLI or scheduled scan shows
**Incomplete**, since the History page sees checkpoints but no finished reports stage. A dashboard
job whose server process died keeps showing Running until the server's startup sweep or a poll of
that job's status page reconciles it (ledger 261116-dead-dashboard-job-shows-running). The
dashboard's Executive page, the sidebar scan date, Trends and notify all keep using the last
**completed** scan while another runs. Scans recorded before 5.29 have no checkpoints and read as
complete.

Compare treats an Incomplete or Running side the same way. Each such side carries Scan History's
badge, a "Comparison is provisional" banner explains that the numbers are not final, and that side's
score, subscores and every count are withheld (shown as a dash), as are the deltas that depend on
them. The Added and Removed lists are labelled "(provisional)". A comparison response that is
malformed, or whose error detail is not plain text, shows the comparison error card instead of
a blank page.

**Export PDF Scan Coverage.** The dashboard's Export PDF (`/print`) carries a "Scan Coverage"
subsection. Its headline counts only the phases that should have run, in the form
`{ran} ran / {skipped} skipped`, then ` / {failed} failed` and ` / {notEnabled} not enabled` only
when those counts are not zero, for example `5 ran / 2 skipped / 18 not enabled`. A phase turned
off in your config counts as "not enabled", not as skipped, and when config-disabled phases are the
only ones that did not run the subsection is not printed at all. Every skip reason has plain wording
(see §22). The subsection renders when the scan recorded phase coverage; a scan with no coverage
data omits it.

**Drift notifications compare scan runs, Trends counts a sensor push (Phase 270).** The drift alert a
scheduled scan sends (Slack, email or webhook) compares the two most recent complete scan runs and
never a sensor push, so a push that lands between two scheduled scans cannot become the "previous"
session and cause or hide an alert. The Trends page still counts each sensor push as its own session,
because a console fed only by sensors would otherwise have no Trends sessions. The score and the
notifier's thresholds are unchanged; only which two sessions the notifier compares moved, so a
scheduled run may alert, or stay quiet, differently from how it did before.

**Notification channels on the Settings page (Phase 270).** Settings › Notifications shows the line
"Internal hosts: allowed by config.yaml" under a channel whose `config.yaml` block sets the
`allow_internal` option, and a notice that saving on the page replaces that block, after which the
channel cannot reach internal hosts. The page never sets `allow_internal`: it is read-only there and
changed only in `config.yaml`.

> **Client Conversation — Trends:**
> "This trend report compares your two most recent scans. New and resolved counts are endpoint-
> based, not severity-based, so they reflect real change even when we haven't recorded a severity
> for every finding. If a finding's severity dropped rather than closed outright — say HIGH to
> MEDIUM — you'll see it listed as a severity transition, which we read as partial progress, not a
> fix-and-reopen."

---

*For scoring implementation details, see `quirk/intelligence/scoring.py`. For finding severity logic, see `quirk/engine/risk_engine.py`. For CBOM classification, see `quirk/cbom/classifier.py`. For the compliance mapping module, see `quirk/compliance/__init__.py`. For QRAMM implementation details, see `quirk/qramm/` and `src/dashboard/src/pages/print.tsx`. For hardware scanning and CBOM device hierarchy, see `quirk/scanner/hardware_*.py` and `quirk/cbom/builder.py`.*

## 16. Remediation Closure State (Phase 180-181)

Phase 180 computes and persists a machine-observed closure state — `open`, `closed`,
`not_observed`, or `resurfaced` — for every tracked remediation item, alongside a per-deadline
burndown aggregation against the Executive Order 14412 dates. Phase 181 renders that state: it now
appears in the HTML report (and the PDF printed from it), the DOCX report, the dashboard, and as CycloneDX VEX
entries in the CBOM. For the full four-state model — what each state means, why an item reads
`not_observed` instead of `closed`, why `resurfaced` is reported separately, and the documented
limits (sensor-origin exclusion, `evidence_only` items, the `unmapped` burndown bucket) — see
`docs/operators-guide.md` §16, which this section does not repeat.

The CLI technical markdown report carries the same section: the burndown table, or, when closure
was refused, the refusal statement instead of the table (see "When closure was not computed"
below).

### Where closure state appears

- The HTML and DOCX reports and the CLI technical markdown each carry a **"Remediation Burndown"** section, with a
  byte-identical advisory caption: *"Advisory - remediation burndown does not
  affect the readiness score."* The caption is duplicated once per renderer by design (matching
  this repo's existing vendor-trend precedent). The three renderer copies (HTML, DOCX, and the CLI
  technical markdown) are held equal by a test — it is not a single shared
  string, but the copies cannot drift apart without that test failing.
- The CBOM carries a `vulnerabilities` array — CycloneDX VEX — with one entry per remediation item.
- The dashboard shows closure state on the roadmap items it already displays (the roadmap detail
  panel's closure-state badge), and the Roadmap page carries its own Remediation Burndown table.
  When closure was refused, the page shows the refusal statement instead of that table; see "When
  closure was not computed" below.

### Reading the burndown

The burndown is reported **per deadline**, never as one number. Each of the two Executive Order
14412 dates — key establishment (2030-12-31) and digital signatures (2031-12-31) — gets its own
row in the burndown table, with its own counts of `open`, `closed`, `not_observed`, and
`resurfaced` findings against that deadline. A third row, `unmapped` (deadline shown as "No
deadline mapped"), counts findings whose only algorithm evidence could not be matched to either
deadline. Whenever a burndown table is shown, this row is in it, even when its counts are zero. A
refused scan's report shows a refusal statement instead of the table (see below), and the dashboard
shows no table for a scan with no remediation fingerprints.

**There is deliberately no total and no "% remediated."** The burndown counts a finding under every
deadline its endpoint's recorded algorithms resolve to, so the same underlying finding can appear
in both buckets.
Summing across deadlines would double-count it. Read each deadline's figures on their own terms; do
not add them together, and do not look for a single readiness-style burndown scalar, because one
does not exist and will not be added — CLOSE-03 eliminated it deliberately.

**How TLS and SSH findings reach the key-establishment row.** Besides an endpoint's certificate key
algorithm, certificate signature field and cipher-suite name, the burndown reads the key exchange
the scan observed on it, and counts it under key establishment when that key exchange is
classical (quantum-vulnerable):

- **TLS 1.2 and earlier:** the key-exchange part of the cipher-suite name, so
  `TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256` counts under key establishment (from ECDHE) and under
  digital signatures (from its certificate). Only the IANA form is split this way; an OpenSSL-form
  name such as `ECDHE-RSA-AES128-GCM-SHA256` is not, and adds no key-establishment count.
- **TLS 1.3:** the suite name carries no key exchange, and the scan does not record the group.
  A completed TLS 1.3 handshake used a classical (EC)DHE key exchange unless the post-quantum
  probe confirmed a hybrid group at the same host and port, so it counts under key establishment
  in that case only.
- **SSH:** the key-exchange algorithms ssh-audit reported. Any classical one counts; an endpoint
  that offers only a hybrid such as `mlkem768x25519-sha256` does not. Without ssh-audit output the
  key exchange was not observed, nothing is inferred, and the finding stays under `unmapped` unless
  another column resolves it.

The extra row the post-quantum probe writes for a hybrid server is never a candidate itself, so
it does not decide the bucket of that server's findings.

### Reading the CBOM VEX entries

Each remediation item's closure state maps to a CycloneDX `ImpactAnalysisState` as follows:

| Closure state | VEX `analysis.state` |
|---|---|
| `closed` | `RESOLVED` (serialized in the CBOM JSON as `resolved`) |
| `open` | `EXPLOITABLE` (`exploitable`) |
| `resurfaced` | `EXPLOITABLE` (`exploitable`; only a resurfaced entry carries `analysis.detail`, "Previously closed; re-detected as of scan …", which is what distinguishes it from ordinary `open`) |
| `not_observed` | `IN_TRIAGE` (serialized in the CBOM JSON as `in_triage`) |

**`not_observed` maps to `IN_TRIAGE` — serialized as `in_triage` in the CBOM's JSON —
never to `NOT_AFFECTED` (`not_affected`).** `not_affected` is a CycloneDX state
that asserts the item was assessed and found not to affect the product — that assertion was never
established for a `not_observed` item; the whole point of `not_observed` is that we did not verify
one way or the other this scan. `in_triage` is the honest reading of "we did not verify," and this
matters more in the CBOM than anywhere else in this guide: the CBOM is a machine-readable artifact
a client may feed directly into their own vulnerability-management tooling without a human present
to add the caveat. A wrong mapping here does not just mislead a reader of prose — it plants an
incorrect safety claim (`not_affected`) inside a downstream automated pipeline.

**A refused scan produces no VEX entry at all** — not an `IN_TRIAGE` entry, nothing. Emitting an
entry would imply an assessment was made for items we explicitly declined to compare. The burndown's
`unmapped` bucket does not affect VEX: entries are per remediation item and keyed on the item's
closure state alone, so an item whose findings matched neither deadline still gets an entry for its
state. The refusal itself is stated in the report's burndown section instead — see "When closure was not
computed" below — never silently absorbed into the CBOM as a blank `IN_TRIAGE` row.

**No VEX entry carries a CVE id, a source, ratings, or a host/port.** These are non-CVE remediation
items, not vulnerabilities in the CycloneDX-source sense — the CycloneDX 1.6 schema's
`definitions.vulnerability` has no required fields, so a minimal, honest entry (an `id` that is the
item's slug, a description, and the analysis block above) is fully legal without fabricating any of
that data. The item slug is the correlation key back to the report's roadmap and burndown sections.

### How open, closed and Not Verified read on a report

- **A finding the scan detected is Open** and its VEX entry is `exploitable`. Earlier releases
  showed detected findings as Not Verified (`in_triage`).
- **A closure appears on the report of the scan that observed it.** The CBOM entry for the item
  is `resolved` only when every instance of that item is closed; while any instance is still
  open the item stays `exploitable`.
- **Not Verified (`in_triage`) means nothing was checked.** Reports for scans stored before this
  release keep their Not Verified rows; they are not rewritten.
- **Comparing old and new CBOMs.** A CBOM regenerated for an old scan still shows `in_triage`,
  while a new scan of the same estate shows `exploitable`, so a comparison of the two will show
  the analysis state change. That is the state model changing, not the estate.
- **Every probe that reported a finding's host:port must have a live row there,** and a probe
  that is healthy elsewhere in the scan does not count. A timed-out, refused or errored row at
  the host:port never closes a finding, and neither does a placeholder row. This includes a
  mail port that timed out or refused the connection. A finding does not
  close while any row at its host:port is a service the scan could not identify (`UNKNOWN`),
  even if another probe there, such as SAML or JWT, answered. A scan that reused cached fingerprint
  results does not count as a recheck, and TLS findings close only on deep TLS scans. The live
  row at the host:port must also carry its probe's own evidence: a TLS finding closes only when
  that host's deep TLS enumeration succeeded, not when the host fell back to a basic handshake
  while TLS was healthy elsewhere.
- **A finding the scan could not recheck stays on its report as Not Verified,** rather than
  dropping out of the burndown. A later scan that rechecks it can usually still close it, and
  once every finding of its remediation item has closed, that item's VEX entry reads `resolved`
  as on any other closure. Some fixed findings stay Not Verified instead;
  `docs/operators-guide.md` §16 "Known limitations" lists the cases.
  Findings carried from scans recorded before this release stay `not_observed` until a scan
  detects them again; after that the normal closure rules apply.
- **Burndown counts the rows of the scan being reported.** In a test with eight plaintext
  hosts, one of which was moved to HTTPS, the next scan's burndown read 14 open and 2 closed
  (each plaintext finding counts under two remediation items, so these figures are not host
  counts; plaintext HTTP carries no algorithm and so lands in the `unmapped` bucket). The earlier scan's burndown then read the same closure, 14 open and 2 closed, where
  before the later scan it read 16 open and 0 closed. A third scan that rechecked the estate
  read 14 open and 0 closed, because closed rows are not carried forward.

### When closure was not computed

If there is no comparable prior scan, or the current scan's scope does not match the prior scan closely enough, closure is
**refused**, not silently skipped. The report states this explicitly and names the differing
axis — for example "Closure not computed: scan scope differs from the prior scan." — rather than
omitting the section. **This must not be read as "nothing closed."** An omitted or all-zero-looking
burndown section would be the false-negative twin of the false-closure risk this whole model exists
to prevent: a consultant reading silence as "no progress" is just as wrong as reading it as
"everything's fine." When you see a refusal statement, the honest response is "we don't have a
comparable answer this run," not "0 closed."

The dashboard's Roadmap page shows the same refusal statement, from the same sentence builder the
reports use, in place of the burndown table; it never shows a burndown table beside a refusal. The
CLI technical markdown, the HTML, PDF and DOCX reports and the dashboard therefore all state a
refusal the same way. A scan stored before this release that has remediation fingerprints but no
recorded closure outcome shows *"Closure state was not recorded for this scan."* on the Roadmap
page instead of a table: the outcome was never stored for it, and the dashboard does not recompute
it later, because a recompute could compare it with the wrong prior scan.

> **Client Conversation — Remediation Burndown:**
> "This burndown section is per deadline, not a single number — we deliberately don't add a
> 'percent remediated' headline, because the two Executive Order deadlines can both apply to the
> same finding and a total would double-count it. And if you see an item marked `not_observed`,
> that means we didn't verify it this run, not that it's clean — the CBOM reflects that same
> distinction as `IN_TRIAGE`, never as 'not affected,' because we never assert something is safe
> without having actually rechecked it."

---

## 17. Confidence Rating and Its Four Factors (Phase 184.1, SCORE-01)

### What the confidence rating is not

The confidence rating measures how much QUIRK trusts its own assessment of the estate — not
whether the estate's cryptography is good. A HIGH confidence rating paired with a poor readiness
score is not a contradiction; it is the correct reading of a fully-plaintext estate we assessed
completely. We are confident in the assessment, and the assessment is bad news. The readiness
score and the confidence rating are deliberately orthogonal: coverage answers "did we assess it,"
never "is it good." Plaintext HTTP, for example, counts as fully assessed for confidence purposes
and is penalized separately, on the readiness score, via `plaintext_http_count`.

### The four factors

`compute_confidence()` (`quirk/intelligence/confidence.py`) produces a 0-100 `confidence_score`
from four weighted factors:

| Factor | Weight | Numerator | Denominator |
|--------|--------|-----------|-------------|
| `coverage_ratio` | 0.35 | `assessed_crypto_count` — endpoints QUIRK actually assessed | `assessable_endpoint_count` — endpoints that were real scan targets |
| `scan_error_ratio` | 0.30 | scanned endpoints whose probe errored | `assessable_endpoint_count` |
| `unknown_ratio` | 0.15 | endpoints classified `UNKNOWN` | all endpoints |
| `tls_enum_coverage_ratio` | 0.20 | TLS cipher/version enumeration actually completed | TLS endpoints found, not counting the post-quantum probe's extra row |

**`coverage_ratio` (weight 0.35).** Both the numerator (`assessed_crypto_count`) and denominator
(`assessable_endpoint_count`) are emitted by `build_evidence_summary`
(`quirk/intelligence/evidence.py`), not derived from the fixed-key `protocol_counts` dict —
`protocol_counts` only counts a fixed list of protocol keys (it did not list the six email/STARTTLS
protocols SMTP-STARTTLS, SMTPS, IMAPS, IMAP-STARTTLS, POP3S and POP3-STARTTLS until Phase 188 added
them) and would silently under-count any protocol missing from that list. The rules:

- **`ADVISORY` and `CLOSED` leave the denominator entirely — they are not scanned assets.**
  `ADVISORY` rows are scanner self-reports (a liveness pre-pass notice, a missing-extra notice,
  `broker_scanner.py`'s cleartext/credential advisories), not endpoints QUIRK probed. `CLOSED`
  rows are TIMEOUT/REFUSED/UNREACHABLE probe outcomes, already filtered out of the client-facing
  technical inventory by `quirk/reports/technical.py`. Neither belongs in a ratio meant to
  answer "of the assets we tried to assess, how many did we succeed on."
- **`UNKNOWN` endpoints and endpoints whose probe errored (`scan_error`) leave the numerator but
  stay in the denominator.** They were real scan targets we tried and failed to assess, which is
  exactly what should lower coverage.
- **Plaintext `HTTP` counts as assessed.** We successfully determined the endpoint uses no
  encryption at all — that is a completed assessment, not a gap in one.
- **A mail port that refused the connection or timed out before any TLS was negotiated is not
  counted at all** — neither as assessed nor as an endpoint in the coverage ratio, the same as a
  closed port, and it does not count as plaintext in the data-in-motion subscore. A server that
  accepts the connection and then errors (for example, one that sends nothing) records a scan
  error and is not assessed.
- **A mail port QU.I.R.K. could not reach is treated like a closed port (Phase 265).** No route,
  a network or host that is down, or a DNS failure is recorded as unreachable. It counts like a
  closed or refused port: not assessed, never plaintext, and no CBOM component.
- **A mail server that answers but does not offer STARTTLS is assessed (Phase 265).** Its
  EHLO or CAPABILITY reply has no STARTTLS, or its POP3 CAPA reply has no STLS. The endpoint
  counts as assessed, records no scan error, and raises HIGH
  "Mail service does not offer STARTTLS" on ports 25, 587, 143 and 110 (see §5). A server that offers STARTTLS and then fails
  the upgrade still records a scan error and is not assessed. Before Phase 265 a server without
  STARTTLS was recorded as a scan error and never assessed.

**`scan_error_ratio` (weight 0.30).** Numerator: scanned endpoints whose probe raised a scan
error, as a fraction of `assessable_endpoint_count`. Points awarded scale with
`(1 - scan_error_ratio)` — fewer errors, more points. This factor reads `scan_error.rate`. Since
formula 2.4.0 that rate leaves out `ADVISORY` and `CLOSED` rows on both sides (connector skips,
an unreached broker target, liveness pre-pass rows, closed ports), the same rows the coverage
ratio leaves out. The high error-rate ceiling below reads `probe_error.rate` instead, which still
counts most of those rows (formula 2.2.0 and later).

**`unknown_ratio` (weight 0.15).** Numerator: endpoints classified `UNKNOWN`, as a fraction of all
endpoints. Points awarded scale with `(1 - unknown_ratio)`.

**`tls_enum_coverage_ratio` (weight 0.20).** Measures how completely TLS cipher/version
enumeration finished across TLS endpoints. Guarded by the `CR-01` rule below. Since formula 2.4.0
the extra TLS row the post-quantum probe writes for each server where it confirms a hybrid key
exchange is left out of both sides of this ratio and of the coverage ratio: it is the same server,
not a second endpoint, so a hybrid server no longer halves the ratio, and it no longer triggers the
"Increase TLS enumeration coverage" roadmap item.

### The deliberate double penalty

An endpoint whose probe errored costs the score twice by design: once by leaving
`coverage_ratio`'s numerator (it was not assessed), and again through `scan_error_ratio` (it is
counted as an error). The same double-counting applies to `UNKNOWN` endpoints, once through
`coverage_ratio`'s numerator and once through `unknown_ratio`. This is intentional, not an
oversight — the two factors measure related but distinct things (assessment completeness and
error rate), and "why was my errored endpoint counted twice" is expected to be the first question
this metric generates from a reader who has not seen this section.

### CR-01: the TLS-enumeration guard

`tls_enum_coverage_ratio` defaults to a vacuous `1.0` when a scan has zero TLS endpoints — there
is nothing to enumerate, so completeness is trivially total. To prevent a zero-TLS scan from
earning a phantom +20 points for enumeration it never performed, the CR-01 guard withholds the
entire `tls_enum_coverage_ratio` bonus whenever `tls_count == 0`, regardless of the ratio's
computed value.

### Rating bands

| Score | Rating |
|-------|--------|
| 85 and above | HIGH |
| 65 and above | MEDIUM |
| 40 and above | LOW |
| below 40 | VERY_LOW |

### High error-rate ceiling (formula 2.2.0 and later)

When more than half of all probed rows errored, the confidence score is capped at 59 (`LOW`).
Exactly 50% is not capped. With every other factor at its best, a 50% scan reads 85 and a 51% scan
reads 59; that cliff is intended, not a rounding artifact.

Since formula 2.2.0 (5.30, Phase 245, SCORE-12) the rate the ceiling reads is the evidence's
`probe_error.rate`: the share of probe rows whose probe failed. A row with a `scan_error` counts as
a probe failure unless its `scan_error_category` is `missing_extra`, `missing_binary`,
`internal_target_refused`, `coverage_gap` or `privilege_fallback`. Those five are coverage skips or
limits of the scanning host, not probes that failed: an optional extra or binary was not installed,
a connector refused an internal target, the host's OpenSSL is older than 3.5 and cannot confirm
PQC-hybrid key exchange, or a non-root liveness pre-pass fell back from SYN to TCP connect. They are
the same advisory-only set the Trends scan-error count leaves out. They are left out of the denominator too: probe rows are all rows
minus the advisory-only error rows, and a row counts once. A scan-error row with no category counts
as a probe failure. Worked example: one assessed TLS endpoint, two unreachable targets and three
refused-connector skip rows give `probe_error.rate` 2 of 3 = 0.6667, so the ceiling applies. Two
unreachable targets still cap a scan, but one assessed endpoint plus two refused-connector skip rows
does not: that scan reads 100 (`HIGH`) under formula 2.4.0 and read 80 (`MEDIUM`) under 2.2.0 and
2.3.0, where formula 2.1.0 capped it at 59 because it read `scan_error.rate` (0.6667, every error
row over all rows).

Nothing else moves. `scan_error.rate` still drives the 30-point `scan_error_ratio` factor and the
roadmap's "Increase scan coverage" item, `scan_error.count` still drives the readiness score, and
the readiness score does not change.

Formula 2.3.0 (5.30.1) keeps the ceiling and changes its input: a config refusal categorised
`invalid_input` no longer counts toward `probe_error`, and an all-targets broker sslyze API error
counts once instead of once per row plus the advisory. The same stored rows can therefore read a
different confidence than they did under 2.2.0.

Formula 2.4.0 changes what feeds `scan_error` and the TLS-enumeration ratio, not the ceiling.
`scan_error {count, rate}` no longer counts `ADVISORY` or `CLOSED` rows and divides by
`assessable_endpoint_count`, so connector skips, an unreached broker target, liveness pre-pass rows
and closed ports no longer lower the readiness score or the 30-point factor; the post-quantum
probe's extra row leaves the coverage and TLS-enumeration ratios (above). `probe_error` is
unchanged, so most of those rows still count toward the ceiling, and `probe_error` now differs from
`scan_error` whenever a scan has any of them. Measured on two-endpoint examples: a scan with one
unreachable connector reads 100 instead of 85, and a hybrid server reads 100 instead of 90. The
same stored rows therefore read a different confidence under 2.4.0. (A separate scanner change
moves confidence the other way for new scans only: a DNSSEC zone whose nameserver answers SERVFAIL
beside a zone that answered is now an error row instead of an unsigned zone, and a two-zone
example reads 78 instead of 100; see the DNSSEC row in §5.)

The block `confidence_factors.high_error_rate_ceiling` reports `applied`, `threshold`, `ceiling`,
`uncapped_score` (the number the scan would have scored without the cap), `rate` (the rate the
ceiling compared, to 4 decimal places) and `rate_source` (`probe_error`, or `scan_error` for the
fallback below), so a capped score is always explainable from the report itself. Evidence that
carries no `probe_error` block (evidence schema older than 1.5.0, such as an `evidence_summary`
written before 5.30) falls back to `scan_error.rate`, which is exactly the 2.1.0 rule, and
`rate_source` then reads `scan_error`.

A fleet scan merged from 5.30.1 sensors counts each sensor's error rows the way the sensor's own
scan does, so probe-error rates and assessable counts match the sensor's. Sensors on push schema
1.2.0 also push their coverage-skip advisory rows, so the merged score, assessed domains,
`scan_error` and `probe_error` match the sensor's own scan; those rows never count as endpoints and
do not move the score. An older sensor does not push them, so the console's `probe_error` for its
rows can be a little lower than the sensor's, and the merged view names that sensor (§22,
"Skipped surfaces in the merged view").

Unanswered mail probes count in the rate's denominator without counting as errors, so a scan
dominated by refused mail ports can stay under the threshold and escape the ceiling.

Confidence is not stored. After upgrading to 5.29.0 the dashboard shows the capped number for
older scans, because it recomputes from the stored endpoints, while report files already written
keep their 2.0.0 number. The same holds for 5.30: the dashboard rebuilds the evidence, including
`probe_error`, from an older scan's stored endpoints and shows its 2.3.0 number, while report files
written by 5.29.x keep their 2.1.0 number.

### `NO_DATA`

`confidence_rating` is `NO_DATA` (with `confidence_score: 0`) in two distinct cases, neither of
which awards a partial score:

1. **Zero endpoints.** The scan found nothing to report on at all.
2. **Zero assessable endpoints.** The scan found endpoints (`totals.endpoints > 0`), but every one
   of them was excluded from the coverage denominator — for example, a port sweep that found
   nothing open plus a single `ADVISORY` notice. Awarding up to 35 coverage points for a scan that
   assessed nothing would be the same phantom-points defect the CR-01 guard exists to prevent for
   TLS enumeration, so this case reuses the same `NO_DATA` shape rather than computing a partial
   score from zero real data.

### D-15: absence of the formula-version marker means the report predates Phase 184.1

Every `compute_confidence()` result produced from Phase 184.1 onward carries a
`confidence_formula_version` field, currently `"2.3.0"` (reports written by 5.30.0 read `"2.2.0"`, 5.29.x read `"2.1.0"`, 5.28.x read `"2.0.0"`). **A report or API response carrying no
`confidence_formula_version` field predates Phase 184.1 and was produced under the older formula**,
in which `coverage_ratio` counted only TLS and SSH endpoints (`protocol_counts["TLS"] +
protocol_counts["SSH"]`) against every endpoint in the scan, including advisories and closed
ports — the exact inversion this phase corrects.

**Where to actually look.** The marker is emitted on exactly three shipped surfaces, and nowhere
else — the absence rule above applies *to those three surfaces only*; a client reading some other
artifact (for example a raw DB row, or a surface this phase does not touch) should not infer a
formula version from its absence there:

1. **`intelligence-{stamp}.json`** (the report bundle's intelligence file, written by
   `quirk/reports/writer.py`) — the field lives at JSON path
   `confidence.confidence_formula_version`.
2. **The executive summary markdown** — in the `## Confidence & Coverage` section, the field
   appears as a literal bullet: `- **confidence_formula_version:** {value}` (emitted by
   `quirk/reports/executive.py`; the bullet is omitted entirely when the value is falsy).
3. **The `/api/scan` JSON response** — the field lives at the same JSON path,
   `confidence.confidence_formula_version`, and is `null`/absent only when the confidence
   computation itself failed (the exception fallback in `quirk/dashboard/api/routes/scan.py`
   explicitly sets it to `None` rather than inventing a version string).

The value is a **scoring-formula version**, deliberately independent of the product version and
of the three separately-drifting `intelligence_version` values (`quirk/config.py`,
`quirk/dashboard/api/routes/jobs.py`, `quirk/reports/writer.py`) — per D-12, reconciling those
three is its own future phase's work, and `confidence_formula_version` must never be "reconciled"
against them; they answer a different question.

Confidence is never persisted: each surface (`reports/writer.py`, `reports/executive.py`,
the `/api/scan` route) calls `compute_confidence()` at render time. The two report writers run once,
when the scan writes its files; the `/api/scan` route recomputes from the endpoints stored for that
scan run on every request. There is no stored confidence value anywhere in the database. This means
the dashboard view of an old scan shows the new-formula number
immediately — no backfill, no migration. Report files already written are not changed. When a client
asks why a confidence rating moved between two report files of the same estate, the answer is
readable from the files themselves: the older one has no `confidence_formula_version` field in
its intelligence JSON or executive summary, the newer one reads `"2.3.0"` in both (reports written by 5.30.0 read `"2.2.0"`, 5.29.x read `"2.1.0"`, 5.28.x read `"2.0.0"`), and this section names
exactly what changed between them.

---

## 18. Timestamps and Time Zones (Phase 184.3, SCORE-03)

### Every timestamp is UTC, and says so

Every timestamp QU.I.R.K. reports denotes a single, unambiguous instant in UTC. API payloads
(`GET /api/scans` and every other dashboard route that returns a datetime field) carry an
explicit `+00:00` offset — `"2026-09-04T15:28:56.218111+00:00"`, never a bare
`"2026-09-04T15:28:56.218111"` — so a downstream tool parsing that string cannot mistake it for
local time. The scan identifier (`scan_id` in `/api/scans` and `/api/scan/latest`) has the same
shape but is an opaque key, not a datetime field, and is returned without an offset. Before this phase, the offset was missing: a client's own tooling (and, in the
dashboard's case, the browser's own `Date` parser) read a naive ISO string as *local* time,
producing a skew of however many hours the reader's machine sits from UTC. That defect is what
this section, and two source-scan gates, now permanently close: `tests/test_timestamp_serialization_gate.py` (Python serialization) and `src/dashboard/src/components/__tests__/new-date-argument-guard.test.ts` (dashboard date parsing).

Two client-visible surfaces apply that UTC instant differently, deliberately:

- **The interactive dashboard** shows times in *your browser's* local time zone, with the zone
  abbreviation visible next to every full date-and-time value (for example `Sep 4, 2026 11:12 AM EDT`). This is
  the one surface that is not fixed-UTC — it is meant to match the wall clock of the person
  looking at the screen, and the visible zone label is what lets you reconcile a screenshot
  against your own clock without guessing which time zone produced it. Three kinds of dashboard
  display carry no zone label: date-only values, relative ages such as `5 min ago`, and the trend
  chart's axis ticks, which show local month/day and hour:minute.
- **`/print` and the PDF / DOCX / HTML report exports** all show the scan instant in fixed,
  labeled UTC, regardless of which machine or time zone generated the export. The report exports
  write it as `2026-09-04 15:28 UTC`; `/print` writes the same instant in the dashboard's date
  format, `Sep 4, 2026, 3:28 PM UTC`. For a scan with a run key, `/print` shows that run's
  identifier stamp (the time the run started), whether or not a scan is picked in the dashboard's
  scan selector: Export PDF now sends the run key of the scan on screen, so the no-selection
  export takes the same path as a selected one. That time can be minutes earlier than the report's
  `Scan Completed` (the newest endpoint `scanned_at`). Only a legacy or sensor session with no run
  key still shows the newest-row time, so `/print` can differ from the report files for a keyed
  scan. This is an open follow-up (ledger 261224-export-pdf-keyed-latest-prints-run-start-time).
  `/print` was deliberately
  aligned to fixed UTC in this phase so that a client comparing a live `/print` view against a
  delivered PDF/DOCX/HTML report reads both in the same zone
  — it does not follow the browser-local rule the rest of the interactive dashboard follows.

### `Scan Completed` vs `Generated`

Every report (executive markdown, technical markdown, HTML, and DOCX) states two distinct
instants, each labeled `UTC` and each under a label that cannot be confused with the other:

- **`Scan Completed`** (`Scan completed:` in the markdown reports) is when the evidence was
  actually collected — derived from the scanned endpoints' own `scanned_at` values, not from when
  the document was produced.
- **`Generated`** (`Generated:` in the DOCX cover and the markdown reports; the HTML cover block's
  matching row was itself corrected this phase from an inaccurate `Scan Date` label, which had
  been silently showing the document-build time rather than any scan instant) is when the
  *document* was built.

A gap between these two values is expected and normal — a report is very often produced some time
after the scan it describes ran, whether minutes or days later. If the scan instant cannot be
determined for a particular report (for example, no endpoint carries a `scanned_at` value), every
report path shows the same explicit marker, `Unknown (no scan instant available)`, rather than
silently substituting the document's build time — a report never claims to know when a scan ran if
it does not.

### Calendar dates are not instants

Certificate expiry (`cert_not_after`) and hardware end-of-life (`eol_date`) are calendar DATES,
not instants: they carry no time-of-day and no zone label anywhere they are rendered. They are
computed and displayed in UTC specifically so that the calendar day itself cannot shift depending
on which time zone happens to render it — an expiry date one day either side of midnight UTC
would otherwise appear to move by a day depending on the reader's local offset, which is worse
than useless for a compliance deadline.

---

## 19. The Severity Floor: Band and Score Are Two Different Things (Phase 184.4, SCORE-04/SCORE-05)

### Where the severity floor came from (Phase 184.4, scoring v2)

Before Phase 184.4, a scan could score 89/100 — comfortably inside the 85–100 `EXCELLENT` range —
while still carrying one open CRITICAL finding, such as an expired TLS certificate. Report
generation halted in that situation with:

```
Report generation halted: executive headline 'EXCELLENT' is inconsistent with 1 CRITICAL
finding(s). Review findings before generating the report.
```

The number was correct under scoring v2. The label was the problem: no consultant can defensibly
call an estate with an open expired certificate `EXCELLENT`. Phase 184.4 fixed this by giving the
**band** — not the score — a severity floor: **any open CRITICAL finding caps the band at `FAIR`**,
no matter how high the underlying number is. Under scoring v2 a scan scoring **89/100** with one
open CRITICAL finding (`TLS certificate expired`, port 9443) and one open HIGH finding (`TLS
certificate is self-signed`, port 10443) therefore showed **score: 89**, **band: FAIR**, and
generated successfully, with the cap explained beside the headline.

### What scoring v3 changed: the number is capped too

Scoring v3 (§3.6) moved the same protection onto the number itself. Open CRITICAL and HIGH
findings now set an absolute **ceiling** on the score, and the band is derived from the capped
number: one or more CRITICAL findings limit the score to 34 (`POOR`), five or more to 25, three or
more HIGH findings to 54, and one or two HIGH findings to 69. The ceiling compresses the score
rather than clamping it, so the example above (computed 89, one CRITICAL) now reads **score 30,
band `POOR`**, not 89 and `FAIR`.

The v2 band floor is still in place as a second, independent guarantee: the report's congruence
guard still refuses a headline band that is inconsistent with the open CRITICAL count, and the band
floor still caps `EXCELLENT`/`GOOD`/`MODERATE` at `FAIR` if a CRITICAL-bearing score ever reached
those bands. Because the v3 ceiling already places a CRITICAL-bearing estate in `POOR`, the floor
rarely binds on a v3 score. A scan whose number already lands it in `FAIR` or `POOR` is unaffected
by the floor.

### What scoring v4 changed: weaknesses are counted, not diluted

Scoring v4 (Phase 234) keeps the v3 ceilings, the band floor and the 84 cap for an estate with no
post-quantum key exchange. It changes how each weakness is weighed inside a subscore: a weakness
now costs `weight × min(1, count / 40) ^ 0.5`, a function of how many endpoints or certificates
carry it, where v3 used the square root of their share of the scan (§3). Scan errors are counted
the same way. RSA, ECDSA and EdDSA certificate keys all take the same −8 agility penalty, the v3
+4 credit for ECDSA is gone, and a post-quantum certificate key can earn the +8 post-quantum credit
(§3.4). The +6 mTLS credit is granted once, when any service requires mutual TLS, so it does
not grow with the number of mTLS services (§3.3). Under v3, scanning more healthy endpoints of the
same estate could raise its score; under v4 it cannot (§3.6). The project's calibration estates keep their v3 scores (100, 78, 46, 24 and
18). A v3 report and a v4 report of the same estate are still not comparable: check the
`Scoring model` row (§27).

### Why a score can still look high next to a CRITICAL finding on an older report

**"Why is my score still 89 if there's a CRITICAL finding?"** On a report produced under scoring
v2, that was the correct reading: the floor capped the *band* only, and CRITICAL findings reached
the number only through the agility subscore's high-impact ratio, which was diluted by the total
finding count. On a scoring-v3 or v4 report this combination cannot occur; check the `Scoring model` row
(§27) to see which model produced a given number. Scores from different scoring versions are not
comparable (§3.6).

### The cap reason: what it says, and where it appears

Whenever the score or band is capped, every report surface shows a short, structured explanation
alongside the headline — not a synthetic scoring driver, not buried in a table, but directly
beside the score/band pair itself. Under scoring v3 and v4 it names the ceiling and discloses the
uncapped figure:

```
1 open CRITICAL finding — score limited to 34 (computed 100)
```

The older v2 band-only form reads `Band capped at FAIR: 1 CRITICAL finding(s) open (score 89/100).`
and is produced when only the band floor applies. Both strings (the `rating_cap_reason` field,
internally) are built only from static band names, counts and integers — never from a finding's
title or description — so every report renderer prints the same string verbatim. The two dashboard
surfaces print the reason from the dashboard's own score, which it recomputes from the database and
which can differ from the report's (see §7.1). The cap
reason renders on **all six** report/dashboard surfaces:

1. **CLI executive summary** (markdown) — a `**Cap reason:**` line directly beneath the Rollup
   arithmetic line (`**Rollup:** 150 ÷ 1.5 = **100**, capped to **34 / 100**`; the rollup shows
   what the division actually produces, then the capped figure).
2. **HTML report / PDF export** — an unlabeled italic line directly below the score card, before
   the Score Decomposition table and the Score Drivers list.
3. **DOCX report** — a paragraph beside the Score Breakdown Rollup line.
4. **Scorecard** (the condensed markdown summary) — a `- **Cap reason:**` line beside the score
   headline.
5. **CLI terminal summary table** — a `Cap reason` row, shown only when the score or band is capped.
6. **Dashboard Executive page and print page** — the same string rendered beside the readiness
   headline, next to the confidence badge.

### What the absence of a cap reason means

If a report with a computed score shows **no** cap reason anywhere, that is a positive statement, not missing data: it
means neither a ceiling nor the band floor applied — there is no open CRITICAL or HIGH finding and
a hybrid post-quantum key exchange was observed. A report generated before Phase 184.4 shipped also
shows no cap reason (the field is simply absent from older score data), which renders identically
to "not capped" rather than raising an error. A score that was not computed (§3.6) never carries a
cap reason, even when CRITICAL findings are open.

> **Client Conversation — The Severity Floor:**
> "Your report shows a score limited well below what the rest of the estate would earn. That's not
> a mistake — the number reflects your overall posture across the scoring dimensions, but it is
> deliberately limited whenever an open CRITICAL or HIGH finding exists, like the expired
> certificate we found on port 9443. We do this because a single unresolved critical issue
> shouldn't let an estate read as 'excellent' even if everything else scores well. The 'Cap
> reason' line beside the headline explains exactly why and shows the uncapped figure — once that
> CRITICAL finding is remediated, the score will reflect the underlying posture again on your next
> scan."

## 19.5 Executive Verdict (Phase 194, VERDICT-01)

### What the verdict is

The dashboard's Executive page renders an **Executive Verdict** panel above the readiness
gauges — a plain-language reading of the same server-computed readiness rating that already drives
the score/band headline elsewhere in this document (§19). It exists to answer, in one glance,
"is this environment quantum-ready" without asking a reader to interpret a 0-100 number
themselves.

Since Phase 279 the panel's exposure sentence counts findings by their `quantum_risk_class`, not by words in
the sentence. The counts can change after the upgrade with no change in the estate, and the score does not
move; the numbers before and after are in §32.6.

### The band mapping

The verdict maps the API's six-value `rating` enum to three plain-language outcomes:

| API `rating` | Verdict label | Color |
|---------------|----------------|-------|
| `EXCELLENT`, `GOOD` | QUANTUM-READY | green (safe) |
| `MODERATE`, `FAIR` | PARTIALLY READY | amber (at-risk) |
| `POOR` | NOT QUANTUM-READY | red (vulnerable) |

### The band comes from the API's rating, never a client-side cutoff

Before this phase, the same panel (built on a code-review-sourced spike, never shipped) derived its
band from a client-side `score >= 80` / `score >= 50` cutoff, independently of the server's own
band computation. That path is gone. The verdict now reads the band **exclusively** from the
`rating` field the `/api/scan/latest` payload already carries — the same field §19's severity-floor
cap acts on — so the verdict and the score/band pair shown elsewhere on the page can never disagree.
The dashboard's regression test pins this with a deliberately synthetic payload, `score: 91,
rating: "POOR"`, which renders `NOT QUANTUM-READY`, matching the rating, not the `QUANTUM-READY` a
naive score cutoff would have shown. No server scoring path emits that pairing: §19's floor never
caps a band below `FAIR`, and whenever the scorer returns a number, its rating is that number's own
band. The payload exists only to prove that the verdict ignores the number.

### The cap reason

When `rating_cap_reason` is set (§19's severity floor is active), the verdict panel shows an inline
note directly beneath the band label:

```
Score capped: <reason>
```

This is not an error and not a second, competing signal — it is the same `rating_cap_reason` string
§19 documents, rendered in the verdict panel as well as the score card. Read a capped score as a
caveat on the number, not a contradiction of it: the uncapped figure reflects the whole posture, the
cap reflects the open CRITICAL or HIGH findings (or the missing post-quantum key exchange) holding
the score back from what it would otherwise be.

### The honest-absence state

Two different causes show two different sentences, so the wording
names the actual cause. Rather than guessing a band from the raw score alone, the verdict panel renders:

```
Readiness score not computed — no domain had assessable evidence.
```

when the scan assessed no domain at all (rating `NOT_ASSESSED`, §3.6). The score gauge shows the same
sentence for a `NOT_ASSESSED` scan. When the rating is missing, or is a value this dashboard does not
recognise, it renders:

```
Verdict not available: no recognised rating was stored with this scan.
```

Neither sentence claims the scan is old: `/api/scan/latest` recomputes the rating from the stored
endpoints on every request, so a missing or unrecognised rating points at what was stored with the
scan, not at its age.

**This is not a poor result — it is an honest statement that no band was computed for this
scan.** Treat it exactly as you would a missing field in any other report section: the absence of a
verdict does not imply "not quantum-ready," it means no scoring domain had assessable evidence (or,
for a payload with no rating, that none was supplied). Re-scanning produces a verdict once the scan
reaches endpoints that at least one domain can assess.

## 19.6 Certificate inventory completeness (Phase 194, DASH-09)

### Only real certificates are listed

The certificates page and the `/print` PDF export list only TLS endpoints that both (a) carry a
certificate subject and (b) completed the TLS handshake without a scan error. A failed handshake
never yields a certificate to inspect — attempting to synthesize or infer one from a failed
connection would fabricate data the scan never actually observed, so the endpoint is excluded from
the certificate table entirely rather than shown with blank or placeholder fields.

### The disclosure line

Whenever any TLS endpoints were excluded for this reason, both the dashboard certificates page and
the `/print` PDF render the same disclosure line above the certificate table:

```
N TLS endpoints failed handshake and are not shown.
```

`N` is the server-authoritative `excluded_cert_count` field on the `/api/scan/latest` payload —
never a client-side re-filter of the certificate list — so a reader can always reconcile the number
of TLS endpoints the scan actually reached against the number of certificates shown in the table.
The line appears identically on both surfaces because both read the same fixed payload; it is
absent entirely when the exclusion count is zero. `N` counts the TLS rows of the scan that are not
listed. It does not count the extra TLS row the PQC probe writes for each server where it confirms
a hybrid post-quantum key exchange (no certificate, no error): that row is the same server, whose
own row is listed, so a hybrid server is not reported as a failed handshake.

### Reading an empty table alongside a non-zero exclusion count

`No TLS certificates discovered in this scan` can appear **at the same time** as a non-zero
exclusion count in the disclosure line above it. Read that combination correctly: it means TLS
endpoints were reached during the scan, but **none** of them completed a handshake that yielded a
certificate — a real finding about the estate's TLS posture, not an empty or failed scan. An empty
certificate table with **no** disclosure line above it means the opposite: no TLS endpoints were
even attempted, which is the genuinely empty case.

## 20. Unreached Broker Target Advisory (Phase 190, TRIAGE-06)

`connectors.broker_targets` (see [`docs/configuration.md`](configuration.md)) lets an operator
name explicit `host:port` broker endpoints to probe in addition to each broker family's default
ports. When an explicitly-named `host:port` entry never responds to *any* probe across all three
broker drivers, the scan records exactly one row with `protocol="ADVISORY"` and a detail message
naming the unreached target (e.g. `"Configured broker target broker.internal:29099 did not
respond to any probe"`).

**What it means:** you told QU.I.R.K. about a specific broker port and it could not be reached
during this scan — worth checking that the service is actually up, the port is correct, and
there is network reachability from the scan host.

**What it does NOT mean:** a *default-port* broker probe that finds nothing produces no row at
all — that silence is by design (a scanner does not report "checked and found nothing" for every
one of dozens of speculative default ports on every host, or the report would drown in noise).
The unreached-target advisory exists specifically because an operator-named target is a
deliberate assertion ("a broker lives here") that deserves an explicit answer, unlike a
default-port probe which is exploratory.

**Advisory, and not part of the score:** the row is `INFO` severity and is not a cryptographic
posture finding. The written report lists it in its findings tables as an `INFO`
"Informational protocol observation" (the dashboard's findings list shows it too). It is not a
scanned endpoint, so it does not count as a scan error and does not lower the readiness score; it
still counts toward the probe-error rate behind the confidence rating's high error-rate ceiling
(§17).

> **Client Conversation — Unreached Broker Target:**
> "You listed `broker.internal:29099` as a broker endpoint we should check, but our scan
> couldn't get a response from it on any of the broker protocols we tried. It isn't a finding
> about your cryptography — it's telling you the target you named wasn't reachable during this
> scan, which is worth double-checking (is the service running? is the port right? can this scan
> host reach it over the network?)."

## 21. Key Reuse (Phase 191, SPKI-01/SPKI-02)

The TLS scanner now fingerprints the public key of every leaf certificate it parses — a SHA-256 digest of
the certificate's SubjectPublicKeyInfo (SPKI), the same construction used by RFC 7469 HPKP
pinning. A "Key Reuse" section appears in every generated report (CLI technical markdown, HTML,
and DOCX; the HTML and DOCX leave it out only when the scan database cannot be read) and shows
which TLS endpoints share the exact same public key. The section covers the reported scan only,
like the exposure map (§23): its counts and clusters come from that scan's TLS endpoints, never
from other scans stored in the same database, which can belong to other engagements. No report
and no dashboard page lists key reuse across scans.

**What the section shows:** a coverage line — `"N of M TLS endpoints have SPKI fingerprints."`, where
`M` counts the scan's distinct TLS endpoints (`host:port`), including endpoints that never carried a certificate
(failed handshakes), but not the PQC probe's extra row per confirmed hybrid server, which is the
same server as its own row —
followed by either a list of shared-key clusters, ordered biggest-first, or an explicit statement
that no shared keys were found. Each cluster identifies the shared key (certificate subject,
public-key algorithm and size, and a truncated fingerprint) and lists every endpoint (`host:port`)
using that key, once. An endpoint recorded twice in the scan, or also present in an earlier scan,
counts once, so it never forms a cluster with itself.

**Known limit: one server under an IP address and a hostname counts as two endpoints.** A scan
stores each endpoint's host as it was scanned and records no resolved address, so a server
scanned once by IP address and once by hostname is two `host:port` entries, and with the same
key they form a two-member cluster. Before treating a two-member cluster as reuse, check whether
its members are one server under two names.

**Why it is advisory-only:** the italic caption directly under the "Key Reuse" heading —
`"Advisory - key reuse does not affect the readiness score."` — is not a formality. Key reuse is
never added to the readiness score, never appears in any severity-ranked findings table, and is
covered by a dedicated firewall test (`tests/test_key_reuse_score_guard.py`) that fails the build
if the scoring module is ever imported into the key-reuse code path. This is deliberate: sharing a
public key across endpoints is an operational/architectural fact, not by itself a cryptographic
weakness with a severity — the same key could be shared safely behind a load balancer, or badly
across systems with different blast radii. Scoring it would either double-penalize a single
certificate's existing weaknesses (already scored elsewhere) or invent a severity judgment the
scanner cannot make responsibly.

**How to read the leverage framing:** each cluster is phrased as
`"Re-keying this certificate remediates N endpoints."` — read this as one remediation action
(rotate this one certificate/key) that closes N exposures at once, not as N separate problems to
fix independently. If a cluster lists 12 endpoints, that is one ticket, not twelve. N counts
distinct `host:port` endpoints in this scan, so it matches the list (see the known limit above for
a server listed under both an IP address and a hostname).

**What the coverage line implies about endpoints scanned before this feature existed:** SPKI
fingerprints are computed at TLS certificate parse time, starting with 5.21.0. There is no
backfill — the raw certificate bytes are not persisted anywhere in the database, so a fingerprint
cannot be reconstructed after the fact for a `crypto_endpoints` row that was written by an older
scan. A row written before this feature shipped keeps `cert_spki_fingerprint` `NULL` for good,
but a report covers only its own scan, so re-scanning the host gives the new scan's report a
fingerprinted endpoint. So if your coverage line reads `"40 of 120 TLS endpoints have SPKI
fingerprints,"` the other 80 are endpoints with no certificate (failed handshakes), or, in a
report regenerated for a scan made before 5.21, rows that predate fingerprinting.

**What "no shared keys detected" does and does not mean:** the zero-reuse sentence —
`"No shared keys detected across N fingerprinted endpoints."` — is a statement about the N
endpoints that currently have a fingerprint, never about all M TLS endpoints in the inventory.
Because unfingerprinted endpoints are excluded from reuse analysis entirely, a report can honestly
say "no shared keys" among a small fingerprinted subset while a much larger unfingerprinted
population remains unexamined. Always read the "no shared keys" statement together with the
coverage line above it, not in isolation.

> **Client Conversation — Key Reuse:**
> "Your report shows one certificate is reused across 12 different endpoints. That's not counted
> against your score — key reuse by itself isn't a severity finding — but it is real remediation
> leverage: rotating that one certificate closes all 12 exposures in a single action instead of
> chasing them one at a time. The coverage line also tells you how many of your TLS endpoints we
> could check for this — anything scanned before this feature existed needs a re-scan before we
> can tell you whether it shares a key with anything else."

## 22. Scan Coverage (Phase 192, OBS-01/OBS-02)

Every generated report (CLI executive and technical markdown, HTML, and DOCX) now carries a "Scan
Coverage" section. In the executive markdown, HTML and DOCX it sits immediately after the
executive-summary metadata and before the readiness assessment; in the technical markdown it comes
before the service inventory. It answers a single question: **which scanner phases actually ran during this scan,
and why did any that didn't run get skipped?**

### What the section is NOT

This section is deliberately distinct from the existing "Confidence & Coverage" section (§17) and
the "Discovery and Coverage" section (§13). Those sections
report **per-endpoint assessment quality** — how many endpoints of a given type were reachable,
liveness-probed, or had enough data for a confident score. Scan Coverage reports **per-phase
execution status** — whether a scanner phase (TLS, SSH, JWT, container, vault, broker, database,
and 18 others) ran at all this scan, independent of how many endpoints it found once it did run.
A phase can run and still contribute low confidence (§17's concern); a phase can also never run at
all, which is what this section discloses.

### Reading the section

The heading is followed by a `{N} ran / {M} skipped` summary line, then one row per phase: ran
rows show the phase's wall-clock duration; skipped rows show the skip reason plus a short,
non-secret detail string (e.g. `connectors.vault_token / VAULT_TOKEN not set`). There are exactly
eleven skip reasons, each implying a specific operator action:

| Skip reason | What it means | What to do |
|---|---|---|
| `disabled-by-config` | The connector/scanner is turned off in your config. | Enable it (flip the relevant `connectors.enable_*` or scanner toggle) if you want that domain assessed. |
| `missing-extra` | The scanner needs an optional Python package that isn't installed. | Install the optional extra that provides the named package (see `docs/operators-guide.md` §2.2, Optional extras matrix). Advisories are per scanner (GCP, Kubernetes and Vault each name their own missing package) and per database driver (PostgreSQL, MySQL), and SNMP, Modbus and BACnet advise `pip install 'quirk-scanner[hw]'` when enabled without it. A core dependency that fails to import reads `<pkg> failed to import (a core dependency; reinstall quirk-scanner)` instead; reinstall the package rather than adding an extra. |
| `no-eligible-targets` | The scanner is enabled, but no targets were configured for it. | Add hosts/addresses to the named config key (e.g. `connectors.vault_targets`). |
| `missing-credentials` | The scanner is enabled and has targets, but the credential it needs to authenticate is not set. The Vault phase checks this before it starts (`connectors.vault_token` / `VAULT_TOKEN`); the S3, AWS, Azure and GCP phases are classified after the attempt, when no usable credential was found; a dashboard submit does not check it. | Supply the named config key or environment variable — see the Effective config panel (`docs/operators-guide.md` §3.1.2) to check credential status before submitting a scan; the panel shows each credential as set or not set and never shows a value. |
| `missing-binary` | A required external tool (semgrep for source code, syft for container images) is not installed. The domain is Not assessed. The skip is not a scan error and does not lower the readiness score or the confidence rating. | Install the tool and re-scan; run `quirk doctor` to see which binary is missing. |
| `internal-target-refused` | Every target of the connector is an internal address that server policy refuses to scan (for example an internal IdP on a `10.x` address). Nothing was attempted against it. | Run the scan from a host whose policy allows internal targets, or change the server's internal-target policy; the New Scan page warns about this before you submit. |
| `auth-failed` | Every target answered but rejected the credentials. The domain is Not assessed. The skip is not a scan error and does not lower the readiness score; it still counts toward the confidence rating's probe-error ceiling (§17). | Renew or replace the credential (for example after an expired SSO session) and re-scan. |
| `unexpected-response` | (5.29) Every target that answered sent something other than the expected document: for a SAML target, neither SAML 2.0 metadata nor an OIDC discovery document (an HTML login page, a 404, other XML); for a JWT target, no JWKS (no `keys` list, an HTTP error, a discovery document whose `jwks_uri` gives no JWKS). (Phase 241) For a database target it also means the client library failed while talking to a server that did answer. The detail names each target and what it returned, for example `not SAML metadata (HTML page)`, `HTTP 404` or `not a JWKS (no keys array)`. The domain is Not assessed. The skip is not a scan error and does not lower the readiness score; it still counts toward the confidence rating's probe-error ceiling (§17). | Check the configured URL: point the SAML target at the IdP's metadata or discovery URL, and the JWT target at the API base URL that publishes the JWKS. |
| `scanner-error` | (5.30) QUIRK could not assess any target, because its own probe library failed rather than the target: today, an explicit broker target (`connectors.broker_targets`) whose sslyze call raised an internal error (§12a). It says nothing about whether the target answered. The detail reads `N of N targets could not be assessed (scanner error)` and names each target, for example `h:9093 (TLS not assessed: sslyze API error (reinstall quirk-scanner))`. The domain is Not assessed. The skip is not a scan error and does not lower the readiness score; it still counts toward the confidence rating's probe-error ceiling (§17). | Reinstall `quirk-scanner` (`pip install -U quirk-scanner`, then `pip check`) and re-scan; if it persists, report the exception class named in the scan's WARNING line. |
| `invalid-config` | (Phase 247) Every entry of the connector was refused as invalid configuration before any probe: a malformed Kubernetes cluster entry, a URL in `source_targets`, an invalid image reference or Kerberos name. The detail names each refused entry. It does not lower confidence or add a Trends outage. | Fix the named entry in your config and re-scan. |
| `failed` | Either the phase started and aborted with an error, or (5.28.2) none of its targets answered and no more specific reason applies. The detail tells them apart: a no-answer row reads `N of N targets did not answer`, and the dashboard empty state says "no target answered" rather than "the scanner stopped with an error". | For a no-answer row, check that the targets are reachable from the scanning host. For an aborted phase, check the error rows / logs for that phase; that case is a runtime failure, not a configuration gap. |

The `{N} ran / {M} skipped` line describes the HTML, DOCX and markdown reports, which still list
every phase, including the ones your config turned off. The dashboard's Export PDF (`/print`) counts
those config-disabled phases separately as "not enabled" (`5 ran / 2 skipped / 18 not enabled`), and
omits the section when they are the only phases that did not run. On `/print` and the Identity page
every skip reason, including `disabled-by-config`, `missing-extra`, `missing-binary` and
`no-eligible-targets`, is shown in plain language rather than as the raw reason slug.

Source code scanning runs semgrep with the ruleset bundled in the package, so it needs no network. It records its phase as `failed` when semgrep cannot load that bundled ruleset (semgrep exit 7, reported as an error saying the bundled ruleset could not be loaded by this semgrep), or when every target failed: a target whose only entries are errors counts as failed, and if only some targets failed the phase reads `ran` with partial failures. A source target list in which every entry was refused (a URL, which is not a local directory) reads skipped `invalid-config`, not `failed`; a refused entry beside a real failure still reads `failed`. When Semgrep is not installed and `source_targets` is set (or Syft is not installed and `container_targets` is set), the phase is recorded as skipped with reason `missing-binary` and the domain reads *Not assessed*; the missing tool is not a scan error. URL targets are refused with "URLs are not supported; clone the repository and list the local directory in source_targets". Source rows carry the bundled rule id and `file:line` and feed the CBOM algorithm list and Scan Coverage. The random and hard-coded-key rules are heuristics and can match code that is not security-sensitive. That failure is a broken semgrep install, not a configuration gap.

A connector reads `ran` only if at least one of its targets answered. A target that answers with
nothing (an empty bucket, a JWT endpoint whose JWKS lists no keys) still counts as answering. From
5.29 a SAML or JWT target counts as answered only when it returned the expected document: SAML 2.0
metadata or an OIDC discovery document for SAML, and a JWKS (directly, or through a discovery
document whose `jwks_uri` yields one) for JWT. Any other answer reads `unexpected-response`. A
coverage skip is not a scan error and does not lower the readiness score: a skipped connector and
an answered-empty one leave the same headline. Most skip reasons still count toward the confidence
rating's probe-error ceiling (§17); `missing-extra`, `missing-binary`, `internal-target-refused` and `invalid-config`
do not. A source scan where every target
fails is recorded `failed` (with a counted error row), not `skipped`, unchanged from 5.28.1 (except that a list refused entirely as invalid configuration reads skipped `invalid-config`), while
other connectors with no answering target read `skipped` with a named reason.

#### When a connector reads skipped

- **An internal IdP on a `10.x` address, refused by server policy:** the phase reads
  `internal-target-refused`; Scan Coverage and the dashboard empty state show that reason.
- **`quirk serve` started under an expired SSO session:** the cloud phase reads `missing-credentials`
  (or `auth-failed` if the service rejected the credential).
- **A SAML target that serves an HTML login page, or a JWT target that answers 404 (5.29):** the
  phase reads `unexpected-response`, and the detail names the target and what it returned, for example
  `not SAML metadata (HTML page)`. Scan Coverage and the HTML report's Scan Coverage table show it; the
  report's TLS Capabilities "Not assessed" note is TLS-only and does not carry it.
- **A JWT target that answers 401 or 403 when no `--auth-*` credential is configured (5.29):** the phase
  reads `missing-credentials` (detail `HTTP 401: no credentials configured`). With a credential
  configured, the same answer reads `auth-failed`. A `jwks_uri` on the target's own origin that answers
  401 or 403 is treated the same way.
- **A database target that fails to connect:** the Data at Rest page shows a failed row (for example
  "PostgreSQL connection failed") for that target, and the phase reads `failed` or `auth-failed`
  when no target answered. (Phase 247) The row's `scan_error` prefix names the real outcome:
  `connection-error:` only when the connection could not be made; `unexpected-response:` when the
  client library failed against a server that answered; `auth-failed:` and `missing-credentials:`
  for rejected or absent credentials. The last three read as "posture incomplete", not as a failed connection.
- **A PostgreSQL server that answered, but the scanner role lacks `pg_read_all_stats`:** the row
  reads "POSTGRESQL posture incomplete" with a neutral Incomplete badge and the `GRANT
  pg_read_all_stats` remediation. It is not a connection failure.
- **A phase that raised (a scanner defect, not the network):** the empty state reads "Failed: the
  scanner stopped with an error (<connector>)" followed by the error text, never "no target
  answered".

**Partial runs.** When some targets answer and others do not, the phase reads `ran` and each target
that did not answer adds one scan-error row (category `target_unanswered`), so a partial result is
visible as such. (Phase 241) A malformed Kubernetes `gke_clusters` / `aks_clusters` entry is one such unanswered target: it reads `not-probed: cluster entry is not a mapping` or `not-probed: cluster entry is missing <key>` in an `invalid_input` error row naming the entry (Phase 247: a configuration refusal, advisory-only, no confidence or Trends effect, not a target-unanswered row) while the other clusters are still scanned. When every GKE/AKS entry is malformed the phase is skipped `invalid-config` and the safety-net row is advisory-only too. **Empty states.** Dashboard pages that have no data for a domain (Data at Rest,
Identity, Motion) state the reason recorded in Scan Coverage rather than a generic "no data" line.
**In the report.** Each connector skipped this way also adds one INFO advisory, "Connector skipped
— no target answered" (category `coverage_gap`), which the HTML and DOCX reports list under
Coverage Gaps and keep out of the findings tables, the same way as a `missing_extra` row. From 5.29
its description says none of the targets returned a usable answer, which stays true for
`unexpected-response` (a target did answer, with the wrong document); the title is unchanged.
(Phase 247) An `invalid-config` skip adds a different INFO advisory, "Connector skipped —
configuration entries refused", also category `coverage_gap`. Its description says every entry was
refused as invalid configuration before any probe and names the entries, and its recommendation is
to correct those entries in `config.yaml`, not to check the network or credentials.

### A skipped phase never fabricates a zero

The absence of a row for a phase is never itself a signal — every one of the 25 scanner phases
is recorded, ran or skipped, explicitly. If a scan predates this feature (before v5.21), the
section states plainly that coverage was **not recorded** for that scan, rather than rendering an
empty or all-zero table. There is no backfill: coverage recording starts at the scan that produces
it, and the only way to get coverage data for an older target set is to re-scan it. Discovery
and the hardware fingerprinting pass are not among the 25 phases and never get a row, on a fresh
or a resumed scan.

### D-14: a domain section whose phase was skipped states its own skip

For the one report section whose *heading itself* — not merely its rows — normally vanishes when
its backing data is empty (the CLI technical report's "TLS Capabilities" section), a skipped `tls_scanning` phase now
makes that heading state "Not assessed — skipped: {reason}" explicitly, on all three surfaces
(CLI, HTML, DOCX), instead of silently disappearing (the HTML and DOCX have no TLS Capabilities
heading otherwise, and add one only to carry this note). Every other scanner phase feeds an omnibus
findings table that renders unconditionally (an empty-state message in the executive summary,
HTML and DOCX; a header-only table in the CLI technical report) regardless
of which phase(s) produced zero data — for those 24 phases, the Scan Coverage section above is the
sole per-phase disclosure surface.

> **Client Conversation — Scan Coverage:**
> "Your report shows the vault scanner was skipped this run because no Vault token was
> configured. That's not a finding against your posture — it just means we weren't able to check
> that domain this time. Add the token and re-scan, and that domain will show up in your coverage
> going forward."

### Skipped surfaces in the merged view

When sensors are merged, the dashboard's Executive page lists the surfaces the sensors did not
scan under **Skipped surfaces (not scanned)**: one line per skipped surface, with the sensor that
skipped it, its host (for a connector, the scanner name such as `db_scanner`), the reason in plain words (for example a database connector that could not reach its targets) and its
segment. Sensors send these rows from push schema 1.2.0 on. A sensor whose latest push uses an
older schema (1.1.0 pushes are still accepted) cannot report them, so the list names it with
"Sensor version does not report skipped surfaces" rather than implying it skipped nothing. The
skipped rows never count as merged endpoints and do not change the merged score. Each sensor's
phase record and a merged coverage or confidence summary are not shown yet.

### `missing-credentials` vs. `disabled-by-config` vs. `missing-extra` — a dashboard scan submitted without credentials (Phase 193)

As of Phase 193, a scan can be submitted from the dashboard's Connectors panel
(`docs/operators-guide.md` §3.1.4) with a connector switched **on** but its credential field left
**blank** — enabling a connector without a credential is allowed, not rejected. For the Vault
connector, whose token has no implicit fallback, that combination produces a `missing-credentials`
row (when `hvac` is installed and a Vault address is set; otherwise the earlier `missing-extra` or
`no-eligible-targets` skip fires first) in this Scan Coverage section, and it reads differently from the other two config-related skip
reasons even though all three sound similar. Other connectors are not gated this way: the database
connectors, for example, deliberately run with no configured credentials and let the client library
read its own defaults (`.pgpass` / `PGPASSWORD` for PostgreSQL). The MySQL connector passes no
password at all and does not ask pymysql to read a defaults file, so it attempts a password-less
login as the configured user (default `root`):

- **`disabled-by-config`** — the operator never turned the connector on at all (`enable_*: false`).
  Nothing was attempted.
- **`missing-extra`** — the connector is on, but the server doesn't have the optional Python
  package installed to run it. The operator can't fix this from the dashboard form; it requires a
  `pip install 'quirk-scanner[<extra>]'` on the machine running the scan.
- **`missing-credentials`** — the connector is on, the code to run it is installed, but no
  credential was available when the Vault phase started (blank dashboard field and no environment-variable
  fallback set). Of these three reasons, this is the one where re-running the *identical* scan with only a credential
  added will change the outcome — nothing else about the target or config needs to change. The Vault
  token is checked before the phase starts; S3, AWS, Azure and GCP are classified after the attempt.

## 23. Exposure Map (Phase 195, MAP-02/MAP-03)

The dashboard carries a new "Exposure Map" tab (`/exposure-map`) rendering a node/edge graph of
**verified-only** quantum-exposure relationships between scanned endpoints. It exists to answer
one question for a consultant preparing a client conversation: "if one of these systems is
compromised, what else is provably connected to it by evidence this scan actually collected" —
never a guess, never an inferred network path.

### What it shows

Nodes are scanned endpoints (`host:port`; the two ends of a hardware crypto-bridge edge are bare
device addresses), plus **certificate-authority hub nodes** (hexagonal,
labelled with the CA's CN) added in v5.25. Edges connect nodes **only** when recorded scan
data proves a concrete relationship between them — there is no topology probing, no `nmap`-style
reachability inference, and no fabricated or assumed path. Every edge that renders carries a
citable evidence string, shown on hover.

### The edge taxonomy

Three edge types ship, each with a distinct color AND line style so a consultant can explain at a
glance *why* a line exists, and so the distinctions survive colorblindness and grayscale printing:

| Edge type | Appearance | What it means |
|-----------|------------|----------------|
| Key-reuse cluster | amber, solid | The two endpoints share the same TLS certificate SPKI SHA-256 fingerprint — the same key material is doing double duty, and compromising one endpoint's key compromises the other's too. Backed by the same derivation `docs/report-interpretation.md` §21 documents for the CLI/HTML/DOCX "Key Reuse" section. |
| Hardware crypto-bridge chain | gray, dashed | A hardware device confirmed (via ARP-evidenced topology, never inferred) to bridge a legacy, non-upgradeable backend behind a PQC-capable front end. Dashed styling (not just color) keeps the distinction legible for colorblind users. |
| Shared certificate authority | red, dotted | Two or more endpoints present certificates issued by the same CA. Drawn as a **hub**: one hexagonal CA node with one edge per dependant, never all-pairs. |

The severity palette is used here purely as a **taxonomy** — three distinguishable relationship
kinds. An exposure edge carries no severity and never feeds any score; a red dotted edge is not
"worse" than an amber one, it is a different *kind* of relationship.

#### Why shared-CA matters, and why it is a hub

A CA's signing key is the highest-value quantum target in an estate. Breaking it lets an attacker
**forge a trusted certificate for every dependant** — without touching those endpoints, and
without any victim seeing an invalid certificate. It is a strictly larger blast radius than key
reuse, and in practice a strictly larger cluster: on the reference chaos-lab estate the largest
key-reuse cluster spans 5 endpoints while the largest shared-CA group spans 10.

The hub shape is deliberate. All-pairs over a 10-member group is 45 edges; over a realistic
enterprise CA it is thousands. A hub is one edge per dependant — linear, legible, and a truer
picture of the relationship, which is *one* CA with *many* dependants rather than a mesh of peers.

A further edge type — **operator-declared reachability** (red, solid) — was specified for this tab
but is **not shipped**: it was deferred to a future release, so the map has the three verified edge
types above only, and there is currently no "declared reachability" legend row or red solid edge
anywhere in this tab.

### Crown jewels (v5.25)

Endpoints named in `assessment.crown_jewels` render with an accent-coloured ring. This is an
**operator declaration, never an inference** — no probe can discover which system a client cares
about, so QU.I.R.K. does not guess. An empty declaration marks nothing, and that is the honest
result rather than a nominated "most important" host. CA hub nodes are never marked, whatever is
declared: a crown jewel is a system the client owns, not an issuer identity.
Only endpoints with at least one edge are drawn, so a declared host with no verified
relationship does not appear on the map at all. See `docs/configuration.md` §Assessment Block.

The most useful reading is often what a crown jewel is **not** connected to. A crown jewel with no
key-reuse edge whose only relationship is a shared-CA edge is a healthy host with an exposure that
is not in the host at all; it is in the authority that vouches for it.

### Scan scoping (v5.25)

The map describes **one scan**. Before v5.25 it aggregated every scan in the database, which on a
24-scan database (measured 2026-09-14 on the multihost chaos-lab estate) rendered 1225 edges across 27 nodes — 32% of them an endpoint joined to *itself*,
95% duplicate rows, and including hosts the displayed scan never touched. The same data scoped to
one scan is 19 edges across 12 nodes. Pass `?scan_id=<ISO timestamp>` to pin the map to a specific
scan; omit it for the latest. The dashboard tab never passes it, so it always shows the latest scan.
Hardware crypto-bridge edges are not scan-scoped: they are built from
each device's most recent successful hardware fingerprint, which can come from an earlier scan. A
database whose endpoint rows carry no `scan_run_id` at all is mapped unscoped, across every row.

Note this differs deliberately from the **report** surface's Key Reuse section (§21), which stays
cross-scan by design (D-03): a report asks "has this key ever been seen reused", while the map
draws "the estate as this scan found it".

### Reading the per-edge evidence

Hovering an edge opens an evidence tooltip labeled "Evidence" naming what was matched — e.g. the
first 12 characters of the shared SPKI fingerprint for a key-reuse edge, the issuing CA for a
shared-CA edge, or the bridging device name for a hardware-bridge edge. Graph edges cannot take
keyboard focus; keyboard and screen-reader users get the same evidence from a visually hidden list
of every edge (type, source, target and evidence). Every rendered edge carries this citation: each
of the three edge builders writes a fixed-text evidence string, the API schema rejects an edge with
an empty one, and the page drops any such edge before drawing. The backend test
(`tests/test_exposure_map_edges.py::test_every_exposure_map_edge_has_evidence`) checks this for
key-reuse and hardware-bridge edges.

### The honest-absence empty state

When a scan produces zero verified edges — the common case until a scan surfaces reused key
material or hardware-bridge evidence — the tab does not render an empty, confusing graph canvas.
It shows:

> **No path data available**
> No verified key-reuse clusters or confirmed hardware crypto-bridge chains were found in this
> scan. Nothing is fabricated or inferred here — check back after a scan surfaces reusable keys or
> hardware bridge evidence.

Read this exactly like any other honest-absence state in this product: it is not a failure or a
weaker result than a populated graph, it is a true statement about what this particular scan's
data did and did not prove. One exception: when the server sets an `unavailable_reason` (the map computation failed, or
there is no completed scan yet), the tab shows "Exposure map could not be computed" and the
server's reason instead, never this honest-absence card.

### The score firewall — exposure map data never affects the readiness score (MAP-03, D-10)

**Exposure map data is advisory and does not affect the quantum-readiness score.** This sentence
also appears in-product, under the tab's heading (shown whether or not the map has edges), so the guarantee is visible to the consultant
directly — not just enforced silently in code. The guarantee is machine-enforced, not aspirational:
`tests/test_exposure_map_score_guard.py` asserts that no `SCORE_WEIGHTS` key name contains
`exposure_map`, `reachability` or `crown_jewel`, and, by AST inspection, that the exposure-map
module does not import the scoring module at all. A scan with a rich, alarming-looking exposure
graph and a scan with none produce identical readiness scores, all else equal — the map is a
topology-and-evidence surface for a client conversation, not a second scoring input.

## 24. Report Branding Placement (Phase 200, v5.25 — RPT-01)

When an operator sets a `report:` block in `config.yaml` (see
[Configuration Reference](configuration.md#report-block-phase-200-v525--rpt-01rpt-02rpt-03rpt-04)),
branding text and imagery are operator-supplied labels, not scan results — nothing under this
section reflects anything QU.I.R.K. discovered on the network. Knowing where each piece appears
helps a reader distinguish "who prepared this" from "what was found":

| Surface | What appears | Where |
|---|---|---|
| HTML / PDF | Cover logo (if `branding.logo_path` or the legacy `assessment.logo_path` is set) + a cover identity block (client, engagement, prepared-by, cover date, confidentiality line) | Cover page, plus the client/engagement + confidentiality line in the end-of-document footer (colophon), which as of Phase 222 (5.27.0) also prints in PDFs |
| DOCX | Same cover logo (embedded picture, or the existing `"[ Insert organization logo here ]"` placeholder when no logo resolves or python-docx cannot embed it, e.g. an SVG logo that the HTML does show) + the same identity fields as cover paragraphs | Cover page, plus a header/footer identity line and confidentiality line |
| CLI (executive summary markdown, scorecard markdown, Rich console scan-summary table) | Client / engagement / prepared-by / cover-date / confidentiality identity **text only** | Header block of each surface — **no logo is ever rendered on a CLI surface** |

### QU.I.R.K. colophon logo (Phase 222)

This colophon logo first ships in 5.27.0. Separately from the
operator-supplied branding above, every HTML, PDF and DOCX report and the dashboard `/print` export
ends with a fixed product colophon: "Generated by [QU.I.R.K. logo] Quantum Infrastructure Readiness
Kit". The CLI markdown reports carry no colophon.

| Surface | Logo variant | Why |
|---|---|---|
| HTML / PDF | Paper-on-Ink variant (`quirk-logo-dark.svg`, SVG data URI) | The on-disk report ground is dark |
| DOCX | Ink variant (PNG picture at the end of the document) | White page ground |
| Dashboard Export PDF (`/print`) | Ink variant | White page ground |

The colophon logo is a fixed product mark: it is not configurable, adds no config key or API field,
and is never recoloured to a client palette. The client cover logo (`report.branding.logo_path`) and
its precedence are unchanged. Operator template overrides (`report.template_dir`) show the colophon
logo only if they reference `colophon_logo_b64`.

**Header logo (Phase 232).** As of Phase 232 the HTML report's on-screen header shows the same
Paper-variant QU.I.R.K. logo instead of a typed product name. The header is screen-only: it is
hidden in print and in the PDF, where the QU.I.R.K. brand appears only in the colophon. If the logo
asset cannot be read, the header shows no logo and no text substitute. Operator template overrides
(`report.template_dir`) show the header logo only when they use the `colophon_logo_b64` variable.

Every field is independently optional — an unset field simply does not render its line/row, on any
surface. If none of the `report.branding.*` fields are set (by the config or by a report profile), no
identity line or row renders on any surface: the branding output is the same as for a config with no
`report:` block at all (a `report.template_dir` override still changes the HTML).

## 25. Finding Storyline Drawer (Phase 202, v5.25 — STORY-01/STORY-02)

### What it is, and where it opens from

The dashboard's findings table has a `Storyline` column. Clicking (or activating by keyboard) the
button in that column opens a drawer in place — the operator never leaves the findings view. The
drawer narrates the finding's quantum-risk story, using the same narrative catalogs the
CLI/HTML/DOCX report uses (`ALGO_IMPACT_MAP` / `REMEDIATION_CATALOG`, introduced in Phase 99), and
shows the finding's score-lift attribution. It is an interactive dashboard affordance only — it is
**not** part of the PDF/DOCX/HTML report, and a reader should not look for it in a deliverable.

The Storyline opens for every finding on the page, including identity-protocol findings (Kerberos,
SAML, DNSSEC, S/MIME, AD CS), container findings and service findings (email, broker, code-signing).
Earlier releases left the button disabled for a finding that carried no endpoint id.

### How findings are identified (Phase 272)

Four different identities are used for a finding, and they are not interchangeable. None of them
is shown on screen.

| Identity | Used by | Changed in Phase 272 |
|---|---|---|
| `finding_key` | One finding within one derived list: the Storyline drawer fetches its story by this key | Added |
| Ticket fingerprint | The Jira label and the ServiceNow `correlation_id` | No. It is the base of `finding_key` |
| `compute_fingerprint` | Remediation-item closure, and the drawer's theme join | No |
| The cross-scan finding tuple | Compare, Trends and notification diffs between scans | No |

`finding_key` is unique within one derived list and stable when the same scan is derived again. It
is built from the ticket fingerprint, which hashes the finding's host, port and canonical title (plus
the instance, for JWKS, SAML, S/MIME and AD CS findings). When two different findings share that fingerprint, the
later ones get a `-2`, `-3` suffix. Because the suffix only separates findings inside one list, a
key is not carried from one scan to another: Compare, Trends and notifications keep the cross-scan
tuple, and a Jira label or ServiceNow `correlation_id` equals the key without any suffix.

Email, broker, code-signing and bearer-token findings now carry the id, segment and sensor of the
endpoint row that produced them, along with their compliance mappings, so the Findings page's
segment filter includes them. Since Phase 279 every one of these has its own protocol filter option
(Brokers, Email, Code signing, Bearer tokens): see §32.

### The theme framing — read this before trusting the number

The number shown in the drawer's attribution panel is **the owning remediation theme's total
lift, conditioned on resolving every constituent finding in that theme** — not this finding's own
contribution. The drawer states this explicitly, verbatim:

> +{N} pts when all {N} findings in this theme are resolved
>
> This is the theme's total lift, not this finding's individual contribution. Resolving this
> finding alone does not yield the full amount.

**No per-finding share is shown, because none exists to show.** Score lifts are not linear in the
number of constituent findings a theme has, so dividing the theme's lift by its finding count would
fabricate a number the scoring engine never computed — and the resulting shares would not sum back
to the theme's real total even if you added them all up. This is the same class of problem Phase
201's score-lift math was built to avoid on the roadmap page, applied to the per-finding drawer.

The drawer also shows a closure sentence — `N of N findings in this theme are verified closed` —
counted from the theme's per-finding closure rows for this scan. The remediation roadmap page does
not show this count. It shows the theme's overall closure state as a badge (Open, Closed, Not
verified this scan, or Resurfaced), which is stored separately from the per-finding rows the drawer
counts, so the drawer's number and the roadmap badge are two different readings.

### Why most findings show no narrative — and why that is correct, not broken

The narrative catalogs (`ALGO_IMPACT_MAP` / `REMEDIATION_CATALOG`) are keyed by
**cryptographic-algorithm keyword** — RSA, ECDSA, DH, DSA, hash-algorithm names, and similar —
matched against a finding's title and description (the report's matcher also reads category and
check ID), and only for CRITICAL, HIGH and MEDIUM findings. They were never keyed by
finding title. That means the highest-volume finding classes in a typical scan — plaintext HTTP,
legacy TLS versions, expired or expiring certificates, self-signed certificates, and certificates
issued by an untrusted CA — carry no algorithm keyword and legitimately show:

> No catalog narrative exists for this finding type yet — the Description and Remediation fields
> above are the available guidance.

**This is faithful consistency with the deliverable, not a gap in the drawer.** The client-facing
report has no narrative for those same finding classes either — the report engine's own
`ALGO_IMPACT_MAP` lookup is the identical keyword match. An honest absence in the drawer means the
dashboard and the report are telling the same story for the same finding, which is exactly what
this feature was built to guarantee (Phase 202's D-05 decision: no fourth narrative generator was
ever written to paper over this). Findings at MEDIUM severity or above whose title or description
names a specific algorithm —
undersized RSA keys, and any non-RSA quantum-vulnerable algorithm (ECDSA, DSA, DH) — are the classes
that reliably do carry narrative text.

The keyword match is whole-word: an algorithm name counts only when it stands on its own, not
inside a longer word. So the report's `HTTP on TLS-designated port` finding (plaintext HTTP on a TLS
port) carries no narrative, because "designated" no longer matches `DES`. Earlier releases matched
plain substrings, gave that finding the DES narrative and listed an "Authentication exposure" risk
for it. The dashboard never emits that title, so the drawer was never affected.

The attribution panel (theme, lift, closure) is independent of the narrative and always renders in
full even when the narrative is absent — an absent narrative never hides or blanks the attribution.

### The drawer's lift matches the roadmap (Phase 264)

The drawer computes the theme's lift for the scan chosen in the dashboard's scan selector (the
latest scan when none is chosen), over the same findings and with the same calibration as the
remediation roadmap. So the drawer's lift equals the roadmap's lift for that theme, including for
rows pushed by sensors and for older rows recorded without a scan run id. Earlier releases showed
no lift for those rows. When the chosen scan does not include the finding, the drawer shows
"Score lift could not be modelled for this theme in this scan." rather than another scan's number.

### The one-theme rule

A finding can, in the underlying data, belong to more than one remediation theme at once. When that
happens, the drawer shows **the specific, title-based theme** and never the `high-impact-findings`
severity catch-all — and it does not mention that a second theme also exists. Showing two
conditioned lift numbers side by side for the same finding would make the non-additivity point above
substantially harder to convey, which is the whole reason the theme framing exists.

**The one exception:** when the `high-impact-findings` severity catch-all is a finding's **only**
matching theme — for example, a TLS certificate using an undersized RSA key, which is HIGH severity
but is not a constituent of any specific title-based theme — the drawer renders that catch-all theme.
Suppressing it in that case would tell the operator the finding maps to no remediation theme at all,
which is false: it demonstrably has one, with a real lift. An operator who reads the one-theme rule
above and then sees a finding attributed to "Triage high-impact findings" should read that as this
exception, not a contradiction.

### What "Not mapped to a remediation theme" means

A distinct message — `Not mapped to a remediation theme — no score-lift attribution exists for this
finding` — appears when no persisted remediation theme claims the finding in this scan at all (for
example, a certificate issued by an untrusted CA, which is MEDIUM severity and outside every theme's
constituency). This is a genuinely different case from the honest-absence narrative message above:
one says "no story text exists for this algorithm class," the other says "no theme owns this finding
at all, so there is no lift number to show."

The storyline distinguishes two cases, using the API field `theme_status` on the finding storyline.
When `theme_status` is `no_theme`, the finding's type maps to no remediation theme, and the message above
is shown (A1a). Every other case shows `This finding's remediation theme could not be determined from
this scan's records, so no score-lift is shown.` (A1b). You see it when the finding's type has a theme but
this scan stored no link to it, such as an old scan, a sensor push or a roadmap that did not raise the theme, or when
the lookup failed. It does not claim the theme is
absent. Before 5.34.1 the drawer also showed a message like this for findings whose theme was stored,
such as plaintext Kafka or weak Kerberos encryption; opening the same scan in 5.34.1 shows the theme.

## 26. Downloading report deliverables from the dashboard (Phase 209, v5.25 — DELIV-01/DELIV-02)

### The five downloadable formats

The Executive page's header row carries a button group — **HTML, PDF, DOCX, CBOM (JSON), CBOM
(XML)** — beside the existing Export PDF button. Each button downloads a file `write_reports()`
already wrote to disk during the scan itself (see "Which scan's
reports you get" below for which scans that covers). **There is no second
rendering path.** Clicking a button does not generate anything new; it retrieves a file that has
existed on disk since the scan completed.

| Format | Contents |
|---|---|
| HTML | The full consulting-grade report as one self-contained HTML file. **Executive Summary:** scan coverage, readiness assessment, score and score decomposition, priority business risks, findings breakdown, score drivers, top findings (risks, drivers and top findings are left out when the scan has none). **Transition Roadmap:** NOW / NEXT / LATER items, then the hardware advisory, lifecycle-change, EOL/Tier forecast, vendor-trend, burndown and key-reuse sections when the scan has data for them. **Technical Appendix:** coverage gaps, all findings, compliance summary, endpoint inventory, algorithm inventory (FIPS 140-3 coverage). |
| PDF | The HTML report printed to PDF: headless Chromium (Playwright) loads the HTML file and prints it, so the PDF carries the same sections. The Hardware PQC Advisory section, collapsed in the HTML report, prints expanded with its device table (see §10). No PDF is written when Playwright is unavailable. |
| DOCX | A shorter, editable Word report. It is built from the same scan data and the same shared content model as the HTML, but by its own renderer, not by converting the HTML. It has the executive summary, scan coverage, readiness assessment, score decomposition, priority business risks, top findings, the full findings table, the remediation roadmap, a score breakdown, and the same conditional hardware, lifecycle, forecast, vendor-trend, burndown and key-reuse sections. It has **no** findings breakdown, score drivers, coverage-gaps table, compliance summary, endpoint inventory or algorithm inventory. Requires the server to have the `[docx]` optional extra installed; see the unavailable-reasons table below for what happens when it is not. |
| CBOM (JSON) | The CycloneDX Cryptography Bill of Materials, JSON encoding. |
| CBOM (XML) | The same CBOM, XML encoding. |

HTML and PDF are the same report in two formats. The DOCX shares their score, rating, findings and
roadmap, but leaves out the technical-appendix tables listed above. When a client needs the
compliance summary or the endpoint and algorithm inventories, send the HTML or PDF; send the DOCX
when they need a document they can edit.

### "Export PDF" is not the same thing as these downloads

The "Export PDF" button on
the Executive page reads as "export the report," but it does something different: it
Playwright-prints the dashboard's own Executive summary view (the React `/print` page, a short
dashboard summary) to a PDF. It is not the same artifact as the "PDF" button in the new download
group above, which serves the full consulting-grade renderer output that `write_reports()` produces.

Relabelling or replacing the Export PDF button was explicitly out of scope for the phase that added
these downloads. The two buttons now sit side by side on purpose — placing the real report next to the
dashboard-print button makes the labelling gap visible rather than hiding it, and is meant to make
this deferral easy to rediscover and close in a future phase, not something a future reader has to
puzzle out from scratch. If you want the full report, use one of the five new download buttons, not
Export PDF.

Since Phase 259 the Export PDF does carry the Hardware PQC Advisory section (§10), with the same columns and caveats as the full report, so a reader no longer loses the hardware advisory by choosing Export PDF.

### If these two downloads' numbers differ, which one do you trust? (Phase 210 XSURF-01..04, Phase 211 legacy-TLS/plaintext-HTTP fix)

The two artifacts above remain genuinely different documents (previous subsection). A regression
test asserts that, for one seeded fixture scan, the report pipeline (the `evaluate_endpoints()` →
`build_evidence_summary()` → `compute_readiness_score()` chain whose output `write_reports()`
renders) and the
dashboard pipeline (`GET /api/scan/latest`, which feeds the Executive page and the Export PDF
button) agree on three numbers: the **headline readiness score**, the **CRITICAL finding count** and
the **certificate count**. That is a test of one fixture, not a guarantee that the two pipelines can
never diverge on a real estate. Read the scope note below before quoting a number to a client.

**Regression-gated:** `tests/test_cross_surface_parity.py::test_xsurf04_three_number_cross_surface_equality`
asserts those three numbers separately, with a check that the CRITICAL and certificate counts are
non-zero on both sides so that two pipelines that both report nothing cannot pass vacuously. The plaintext-HTTP and legacy-TLS evidence
counts are pinned for both finding vocabularies in `tests/test_evidence_finding_vocabulary_parity.py`.

**What changed to get here.** Two scoring inputs in `quirk/intelligence/evidence.py` were keyed
off finding **titles** or finding **severity labels**, which the report and dashboard pipelines
populate from two independently-maintained vocabularies by deliberate design. `plaintext_http_count`
now matches findings via a title bridge instead of an exact-string comparison across those two
vocabularies. More significantly for anyone comparing scores across scans: the
"Legacy TLS versions present" Modern TLS contributor is **no longer driven by the count of ALL
LOW-severity findings** — a proxy any newly-added LOW-severity finding class could silently
inflate, whether or not it had anything to do with TLS — **but is now derived from which endpoints
actually accept TLS 1.0/1.1** (`legacy_tls_count`). The same count also includes endpoints that
offer only SSLv2 or SSLv3, so an SSLv3-only server scores no higher than a TLS 1.0-only one. Before this fix the same scan could score
differently on the two pipelines. If you re-run an older scan and its Modern TLS or Hygiene
subscore differs from what was previously reported for the same estate, that is this contributor
change, not a regression.

**What this gate does not claim.** The finding title `"HTTP on TLS-designated port"` is now
emitted by the dashboard pipeline too, including for ports in the console's
`scan.tls_designated_ports` (Phase 266). The remaining gap is per-scan configuration: the dashboard
and the other derived surfaces use the console's current ports, not the ports of the config a scan
ran with. If those differ, the dashboard counts the service as ordinary plaintext HTTP (or the
reverse) while the report counts it under the separate "HTTP on TLS-designated ports" Hygiene
contributor. The two contributors weigh differently, so the headline scores diverge.

**What this means in practice:** the two pipelines' headline scores agree for the fixtures the
regression tests cover. If you ever see the headline score, a subscore, the CRITICAL count, or the
certificate count differ across the two pipelines for the same scan, check the known cause
first: a report-side `"HTTP on TLS-designated port"` finding on a scan whose config designated
different ports from the console's. The calibration is no longer a cause:
both pipelines score a scan with the profile and `intelligence.calibration_overrides` it recorded
when it ran (§3.6, "One scan, one calibration"), whichever scan you are viewing. Any other
divergence is a defect to report, not an expected artifact difference.

### Formats can be unavailable, with a reason

Any of the five formats may be shown disabled, with the reason visible in a tooltip (Executive page)
or beside the format (Reports dialog). The reasons you may see, quoted verbatim from the UI:

- `No scan has run yet.` — no scan this server knows has a report set yet. This is the state a fresh
  install shows; it is not an error.
- `No report files were found for this scan on the server.` — you asked for a specific scan and the
  server has no report files for it: the scan was pushed by a sensor (its reports were never on this
  server), its files were deleted, or its run-stats file is missing.
- `This scan is still running. Reports appear here when it finishes.` — the selected scan has not
  finished.
- `DOCX requires the optional extra: pip install 'quirk-scanner[docx]'` — the server does not have the
  `[docx]` optional extra installed. Every other format is unaffected. Install `'quirk-scanner[docx]'` on the server.
- `This format failed to render for the latest scan. Check server logs.` (latest) or `This format
  failed to render for this scan. Check server logs.` (a specific scan) — the report set exists, but
  this format's file is missing from it: it failed to render or was skipped (for example, PDF
  rendering requires Playwright, which can fail independently of everything else).
- `This report was not written for this scan.` — the Reports dialog's fallback when a format is
  unavailable and the server gave no reason.

A disabled button with a reason is never a silent empty control, and a failed download is never
saved as a file: the page checks the response status first and shows a failure message instead.
The manifest that drives this button group always lists all five formats, each either available or
with one of the reasons above; if the server cannot read its config or output directory and no known
dashboard job or scheduled run has a report set, every format shows `No scan has run yet.` If the
list itself cannot be loaded (network error or a server error), the page says so and offers **Reload Report List** instead of showing a misleading list.

### The scan-time line

Above the button group, a line discloses which scan's artifacts you are about to download:

- `Report from scan: {date}` — the normal case; `{date}` is the scan's run-stats `ended_utc`.
- `Report artifacts found — scan time unknown` — artifacts exist on disk, but the run-stats file
  that would carry the scan's timestamp is itself missing (for example, after an interrupted or
  crashed run). The report is still real and still downloadable; only its recorded timestamp is
  unknown, and that is disclosed rather than invented.
- `No report artifacts yet — run a scan first.` — every format is unavailable, which
  normally means no artifacts exist at all (the same condition as the `No scan has run yet.`
  per-format reason above).

### Which scan's reports you get, and why

**Executive page.** The five buttons follow the scan selected on the page. With no scan selected they
download the **reports of the scan the page is showing**, which is the latest complete scan (the one
with the newest scan time, the same scan the page's score and findings come from). Its files are looked
up among scans started from New Scan (`output/jobs/<job-id>/`), scheduled runs, and scans that wrote to
the configured output directory (`output.directory` in the config file `QUIRK_CONFIG_PATH` names,
default `./config.yaml`). If that scan has no report files on the server, every format is unavailable
with `No report files were found for the latest scan on the server.`; the page never substitutes a
different scan's report. Only when the page shows no scan with a run id (no data yet, or data from
before scan run ids) does it use the newest known report set, where within a directory the newest
`run-stats-{stamp}.json` group wins; and when that finds nothing and the configured output directory
holds no run-stats file at all, the newest `report-{stamp}.html` is served (then the scan-time line
reads "scan time unknown").

**Scan History.** Every row, including running and incomplete scans, has a **Reports** button. It opens
a dialog that lists the five formats for that scan and downloads any available one. Formats that were
not written are disabled with the reason shown.

**How the scan and its files are tied together.** The files are named with the moment the report was
*rendered* (`report-{stamp}.html`, etc.), not the scan's own identifier (`scan_run_id`); on a long scan
those two instants can differ by the scan's full duration. The `run-stats-{stamp}.json` file written
in the same set records the scan's `started_utc`, which is the value stored as `scan_run_id`, and the
server uses it to find the files for a scan. **A report set is offered only when this server's
database knows that scan.** Report files copied in from elsewhere, or left by a scan the database has
no record of, are not listed even though they sit in the output directory. See
`docs/operators-guide.md` §3.1.7 for the per-scan endpoints.

### Auth when a token is configured — a plain browser link will fail

These downloads are served by the same auth-gated API as the dashboard's other data routes (only
`/api/health` and `/api/config` are open). When an API token is configured (`QUIRK_API_TOKEN`, or
`security.api_token` in the config file), a Bearer token or `X-API-Key` header is required; with no
token configured, auth is disabled and the routes pass through. The dashboard's own download buttons
already attach the header for you. If a token is configured and you try to fetch a report artifact
yourself with a bare `curl` command or a plain browser navigation to the URL, you will get a `401`
response instead of a file — and a saved
`401` response body looks exactly like a corrupt or truncated download. See
`docs/operators-guide.md` for the correct authenticated `curl` invocation.

---

## 26b. Health Check page (Phase 251, GUIFIRST-02)

The **Health Check** page (sidebar, `/health`) shows whether the machine running the dashboard server is
ready to scan. It runs the same ten checks as `quirk doctor`, on the server and not in your browser,
and it reads `GET /api/doctor`, which needs the operator token when one is configured. It checks only
when you open it or select **Run Health Check Again**.

The summary at the top reads one of three ways:

- `All checks passed` — every check is OK or Not applicable. The server is ready to scan.
- `Ready, with N warnings` — nothing failed. Scans run, but the areas a warning names (for example, a
  missing `syft` or `semgrep`, or a network lookup that timed out) may read `Not assessed` in reports.
- `N checks failed` — fix the failed checks below. Scans may not run correctly until they pass.

Each row has one of four statuses: **OK**, **Warning**, **Failed** and **Not applicable**. The Details
column says what was found, and a `Fix:` line gives the remediation when there is one. A row with an
**Informational** badge (the `nmap`, `syft` and `semgrep` binaries, the QRAMM module and network
connectivity) can warn but never counts as a failure. The Dashboard process row is always Not
applicable here: "You are viewing this page, so the dashboard is running." The network check gives up
after about five seconds and reports a Warning rather than hanging the page; if an earlier lookup is
still pending, it reports `DNS lookup timed out (an earlier lookup is still pending)` instead of starting
another. A check that fails with an internal error shows Failed with `This check could not be completed
because of an internal error.`, and the other rows still appear. Run it again after you
install a missing tool or fix the configuration. See `docs/operators-guide.md` §3.1.11 for the
endpoint.

---

## 27. Which scanner produced this score (v5.25 — scan summary identity rows)

The CLI scan summary ends with three identity rows. Two of them are new, and they exist to answer
a question the report could not previously answer at all: **which build of the scanner produced
this number?**

```
Platform version   5.21.0
Scoring model      v4.0
Scanner build      a612e60fd3a2
```

When `report.branding` is set, its identity rows (Client, Engagement, Prepared by, Cover date,
Confidentiality) print after these three.

### Why "Platform version" is not enough

`Platform version` is the released package version. It names **the release, not the code that
ran.** `pyproject.toml` does not bump on every change, so a scanner running months of unreleased
commits still prints the version `pyproject.toml` declares, which is normally the last PyPI release.

That gap is not theoretical. On 2026-09-14 a chaos-lab scan reported a confident **91/100**. The
same evidence scores **15/100** under the scoring model that had been on `main` since earlier that
day — the scan was running a container image built before the change. It exited `0`, wrote eleven
report artifacts, and warned about nothing. `Platform version` read `5.21.0` in both the stale and
the current case, so nothing in the output distinguished them; only the magnitude betrayed it, and
only to a reader who already knew both numbers.

### Scoring model

The scoring model version, read live from the scanner's own `SCORING_VERSION` constant.

**This is the row that matters for comparing scores.** Scores from different models are not
comparable. v3 is materially stricter than v2: every reference estate the project re-scored
dropped under it (a 31-host estate went from 87 to 18, and three smaller reference estates from
95 to 78, 91 to 46 and 85 to 24). v4 (Phase 234) weighs each weakness by its count rather than its
share of the scan, so those reference estates keep their v3 scores, while the same scan can still
read differently under v3 and v4 (§3.6, "What moves under scoring v4"). If you are comparing a scan against an earlier one, compare this row first. If it differs, the
two numbers do not measure the same thing, and a "score improvement" or "regression" between them
is an artifact of the model change rather than a change in your estate.

### Scanner build

The commit the running scanner was built from, resolved in this order:

1. `$QUIRK_BUILD_SHA`, baked in at image build time — preferred inside a container, where a `.git`
   directory (if any) describes the build *context* rather than the installed code.
2. The repository's `.git`, for an editable or development checkout.
3. `unknown`, when neither is found.

**`unknown` is a deliberate, honest answer, not a defect.** A normal `pip install quirk-scanner`
has no commit to report. The value is never substituted with the package version — doing so would
recreate precisely the ambiguity these rows exist to remove.

The `.git` lookup reads only QU.I.R.K.'s own checkout: the directory that holds the `quirk/`
package, and only when its `pyproject.toml` names `quirk-scanner`. A wheel installed into a
virtualenv that sits inside some other git checkout reports `unknown`, not that checkout's commit.

To make a container image self-identifying, pass the SHA at build time:

```bash
docker compose -p chaoslab --profile multihost build \
  --build-arg QUIRK_BUILD_SHA="$(git rev-parse HEAD)" mh-prober
```

Without the `--build-arg`, the image still builds and scans normally; its summary simply reports
`Scanner build unknown`.

## 28. Certificates Page Expiry Sorting (Phase 213, v5.25 — UIFIX-01)

The Certificates page's Expiry column header is clickable and sorts the certificate inventory table
by expiry date. The first click sorts ascending (soonest-expiring first); a second click reverses to
descending. Certificates with no recorded expiry (a null value) sort to the end of the table in both
directions, so they never displace an expiring certificate from the top of an ascending sort.

The sort key is the parsed expiry `Date`, not the formatted display string. This matters because a
naive string sort on a rendered date (e.g. `"04 Jan 2027"`) orders lexicographically rather than
chronologically, which looks almost correct and is therefore a worse defect than an obviously broken
sort — a certificate expiring in January 2027 could appear to sort before one expiring in 2026. The
column header also exposes `aria-sort` (`none`, then `ascending`, then `descending`) across clicks for
assistive technology.

## 28b. New Scan Report Details, Clone and the Server Settings page (Phase 250)

These are dashboard surfaces rather than report sections, but they decide what a report says.

**Report details on New Scan.** The collapsed **Report details** panel sets the assessment name, report
owner, time zone, data classification and crown jewels for that scan. The values land in the scan's
assessment block, so they appear wherever the report shows values configured on the CLI (the assessment
name, owner, time zone and data classification), and the crown jewels as the accent-ringed endpoints described in "Crown jewels" in the Exposure Map section above. A blank field
keeps the `config.yaml` or default value. The old Data Classification control in the Advanced panel moved
into this panel and writes the same setting.

**Clone and a scan's configuration.** Cloning a scan on the history page restores its whole configuration,
so a repeat scan is comparable with the original; credentials and an uploaded OpenAPI spec are not copied
and must be supplied again.

**The Server Settings page.** The **Server Settings** page (sidebar, `/settings`) changes server policy
that can alter what a scan finds or whether it may run: whether internal addresses may be scanned, the
trusted-targets allowlist, cleartext broker probes, insecure JWKS fetches, notifications, remediation
aliases and hardware data retention. Remediation aliases saved there are applied by dashboard-launched
scans, so re-scan closure and the burndown match moved hosts the same way they do for a CLI scan with the
same aliases; trend deltas still ignore aliases. The page's Change history shows who (a token fingerprint)
changed what and when. See `docs/operators-guide.md` §3.1.10.

## 29. Dashboard Colours Follow the Active Theme (Phase 213, v5.25 — UIFIX-02)

Every dashboard page — including the three Cytoscape-rendered graph pages (Roadmap, CBOM's Graph
tab, and the Exposure Map) — now resolves its colours from the active theme's CSS custom properties
rather than from hardcoded hex or HSL literals baked into the page source (with the exceptions
listed below). Toggling the sidebar
theme control re-colours a page immediately, without a reload, including graphs already on screen:
node fills, edge colours, legend swatches, badges and severity-tier colouring all re-resolve to the
newly active theme.

Some fixed colours are the exception and do not change with the theme: the teal advisory
accent and the improved/worsened drift-direction colours on the Hardware and Compare pages, the
sidebar's vertical accent colour, the brand logo's green, white text on solid-colour badges on
several pages (for example CBOM, Findings and the Migration Roadmap), the black backdrop behind
dialogs and side sheets, the QRAMM scorecard's benchmark-radar fill, and the Hardware page's yellow
caveat banner, which uses one fixed yellow pair for light mode and another for dark mode.

**The exported PDF is deliberately theme-independent.** "Export PDF" runs in a fresh, cookie-less
Playwright context that always renders the print surface in its own fixed light palette, regardless
of whether the live dashboard session that triggered the export was in light or dark mode. A PDF
exported from a dark-theme session and one exported from a light-theme session are equivalent — this
is intentional, not a bug: the printed deliverable is a client-facing artifact and is not expected to
carry the operator's personal theme preference.

## 30. Keyboard Access to Table Regions (Phase 219, 5.27.0 — KBD-01)

Every table on the dashboard that is too wide or too tall for the space it renders in now becomes a
single stop in the page's Tab order. Tab to it, and the arrow keys — ArrowLeft, ArrowRight, ArrowUp,
ArrowDown, PageUp, PageDown, Home, End (where the browser's native handling applies them to the
table's overflow axis) — scroll it in place, the same way a mouse wheel or scrollbar drag would. A
visible focus ring appears around the table region when it receives keyboard focus; it does not
appear when the same region is clicked with a mouse, so sighted keyboard users get an unambiguous
cue without a ring appearing on every mouse interaction.

A table that already fits its space adds no Tab stop at all, and no screen-reader region — there is
nothing to scroll, so there is nothing to announce. A table that does overflow is exposed to a screen
reader as a named region. On the pages built from several tables side by side (CBOM Viewer,
Compare, Data at Rest and Motion; for example Data at Rest's database,
object storage, Kubernetes secrets and vault panels, or Compare's several findings-and-subscore
tables) each region carries its own distinct name, such as "Database encryption findings" or
"Endpoints only in scan B," so a screen-reader user can tell which table they have landed on without
reading its contents first. Every other table uses the generic name "Scrollable table," including
the per-scan coverage tables that rows on the Scan History page expand.

The accepted accessibility exception that previously covered this gap (`scrollable-region-focusable`
in `src/dashboard/tests/a11y/ACCEPTED-VIOLATIONS.md`) was **withdrawn** in Phase 219, not renewed —
the underlying behavior is now fixed at the source, in the shared `Table` component, rather than
accepted as ongoing debt.

## 31. Identity and Certificate Findings (Phase 238, 5.29)

Phase 238 added findings for weak JWKS keys and weak certificate signature hashes, reads mTLS
rejections that arrive after the TLS handshake, and stops reading a wrong answer from a SAML or JWT
target as a successful scan. Every finding below comes from one shared rule set, so the report and the
dashboard show the same title and severity.

### Weak JWKS keys (IDENT-05)

The JWT/API connector inventories every key in a target's published JWKS. Each key is checked once,
first match wins: `alg: none` (CRITICAL), published private or symmetric key material (CRITICAL), an
HMAC algorithm or an `oct` key without material (HIGH), an RSA key below 2048 bits (HIGH). The titles
and actions are in §5. Healthy RS256, ES256 and EdDSA keys produce no finding; they appear in the CBOM.
Keys that share a `kid` are each checked; an identical key listed twice at the same target is
counted once.
The findings appear on the report, on the dashboard Findings page and on the Identity page's
JWT/JWKS card. The JWT scan record keeps only the key metadata it needs.

The score moves only through the existing severity ceiling (§19): one open CRITICAL caps the score at
the top of POOR, one open HIGH at the top of MODERATE. A weak JWKS key therefore lowers the score
only where no other finding already applies an equal or tighter cap. On the Phase 238 lab run the
full estate already held an expired-certificate CRITICAL, so its score stayed 29 with or without the
JWT targets; with that port left out, the JWKS findings lowered it from 45 to 29 on the report, the
intelligence JSON and the dashboard alike. No new score weight was added and `SCORING_VERSION` stays
4.0.

### Weak certificate signature hash (DETECT-07)

"TLS certificate uses a weak signature hash" is raised for a TLS leaf certificate signed with SHA-1,
MD5, MD4 or MD2: HIGH for a CA-issued leaf, LOW for a self-signed one (the self-signed finding already
carries the HIGH). Only the leaf certificate is stored and checked. A weak hash on an intermediate
certificate, or on an email or broker certificate, raises nothing yet (tracked in the ledger).
Dashboard scores of existing scans that hold such a leaf drop the next time they are viewed, because
the dashboard derives findings when the page loads.

The same phase made the undersized-RSA rule identical on both surfaces: an RSA or RSA-PSS key from 1
to 2047 bits is HIGH. A recorded key size of 0 means the size could not be determined, not a 0-bit
key, so it no longer raises the HIGH on the report; an RSA-PSS key under 2048 bits now does.

### RSA-PSS keys (DETECT-18)

A certificate whose public key is an RSA-PSS key (algorithm id-RSASSA-PSS, an RSA key restricted
to PSS signatures) is stored as `RSA-PSS` with its size, by the TLS, email and broker scanners. A
PSS signature on an ordinary RSA key stays `RSA`. An RSA-PSS key raises exactly the findings an RSA
key of that size raises: the MEDIUM "TLS certificate uses quantum-vulnerable RSA key" from 2048 bits
(before, none), the HIGH "undersized RSA key" below 2048, and the same compliance and PQC deadline
rows, FIPS status and score. Closure, tickets, Trends and Compare treat RSA and RSA-PSS as one key
type, so rescanning the same certificate shows no change.

**What you will see after upgrading.** Stored rows are not rewritten, so old scans keep `RSA`. After a
rescan the Certificates table reads `RSA-PSS 2048b`, and the CBOM names the key component
`RSA-PSS-2048` instead of `RSA-2048`: an export filtered on the text "RSA-2048" or a CBOM diff by
component name sees a new name. The findings are unchanged, and 1024-bit RSA-PSS findings still say
"RSA". The code-signing, S/MIME, AD CS and SAML parsers still call an RSA-PSS key RSA.

### mTLS required after the handshake (DETECT-06)

A server that requires a client certificate under TLS 1.3 usually completes the handshake and rejects
the client afterwards. QUIRK now reads that rejection in three ways: sslyze's client-authentication
result when it reports the certificate as required; a TLS `certificate required` alert received after
the handshake; or an HTTP answer with status 400, 403, 495 or 496 whose text says a client certificate
is missing (for example nginx's "No required SSL certificate was sent"). A plain 400 or 403 without
such text is never read as mTLS.

The post-handshake check first listens for about half a second without sending anything. An alert in
that window counts; any bytes the server sends first (a mail or directory banner) end the check with
no result. Only then does QUIRK send one `GET /` request, and only on a port that is not a well-known
non-HTTP TLS port (465, 563, 636, 853, 989, 990, 992-995, 3269, 5061, 5223, 5671, 6514, 6697, 8883)
or when the server negotiated HTTP through ALPN. The read is capped at three seconds and never fails
the row. On the lab run the check took 0.014 s on the mTLS port.

Such a row keeps everything observed before the rejection: the TLS version, cipher data and
certificate, and every certificate finding. It carries the INFO "mTLS required", which the dashboard
now shows too, and still earns the +6 mTLS presence credit (§3.3). Closure treats it as assessed, so a
fixed certificate finding on an mTLS endpoint can close (§16). TLS 1.2 endpoints that require a client
certificate now also come through as a full TLS row with the INFO "mTLS required", instead of the
MEDIUM "TLS handshake blocked assessment", so their findings and score can move. In the technical
report such a row shows its observed TLS version in the Service Inventory and is no longer listed
under TLS Blockers; a row whose handshake itself was refused is still listed there.

### SAML and JWT targets that answer with the wrong document (IDENT-07)

A SAML or JWT target counts as answered only when it returned the expected document (§22). Anything
else reads `unexpected-response` with a named detail, the phase is skipped when no target qualified,
and the skip counts toward the confidence rating, not the readiness score (§22). SAML metadata served with a byte-order mark, or SAML metadata
served from a `.well-known` URL, still reads answered. The dashboard and the Export PDF show the reason
in words; they do not show the internal outcome code. Scans of SAML or JWT targets that used to read
`ran` with no results can therefore read skipped from 5.29.

## 32. Identity cards, Findings filter, risk class, Data in Motion and QRAMM areas (Phase 279)

Phase 279 changed what several dashboard pages say. It changed no score: the scoring weights, rules,
curve and `SCORING_VERSION` (4.3) are untouched, and so are finding titles, severities, descriptions,
recommendations, finding keys, ticket fingerprints, closure keys and the findings JSON file. Labels,
counts and filter choices can change after the upgrade although the estate did not (see §32.6).

### 32.1 Identity cards: what each label means

The Identity page shows one card per protocol: Kerberos, SAML/OIDC, JWT/JWKS, DNSSEC, S/MIME and AD CS.
The card's number is its count of findings. The old label "Clean" is gone, because a card that holds
findings is never clean. The label comes from the worst finding on the card, then from what is known
about its checks:

| Label | When |
|-------|------|
| Critical | at least one CRITICAL finding |
| At Risk | at least one HIGH finding, none CRITICAL |
| Needs Review | at least one MEDIUM finding (and none worse), or a finding whose severity the page does not know |
| Low Risk | at least one LOW finding and none worse |
| Failed | no finding above INFO and the protocol's scanner stopped with an error |
| Incomplete | no finding above INFO and at least one check did not finish, or the phase tried and has no result |
| Info only | findings, all of them INFO, and every check finished |
| Ran | no findings and the phase ran |
| Skipped | no findings and the phase was not run for a configuration or input reason (for example a missing extra, a missing binary, no eligible targets, missing credentials, an internal target refused, or an entry refused as invalid configuration), with the reason beside the label |
| Not Scanned | the phase was off, or the scan holds no record of it |

A check that did not finish is shown whatever the findings say. With a worse finding the label stays the
severity label, and the note under it reads "1 check was not completed" or "{n} checks were not
completed". The note also appears under Incomplete. Notes for a phase that tried and got no result
read "no target answered", "credentials rejected", "a target answered with something other than the
expected document", "a target could not be assessed (scanner error)" or the recorded reason; "reason not
recorded" appears when the record has none (a phase restored from a resumed scan reads this although the
earlier run may have been fine). A crashed scanner reads "the scanner stopped with an error".

What counts as a check that did not finish: a failed SAML or JWT target of a phase that ran; a Kerberos
check that got no usable answer (no reply, an unreadable reply, no encryption types listed, an unknown realm
or principal); a failed AD CS
enumeration area or a CA that could not be assessed; a DNSSEC or S/MIME target that could not be checked;
and a protocol row stored with a scan error. One failed target is one check, however many rows it left.
The AD CS coverage-gap rows and ADVISORY rows never count. A card whose phase was refused for its
configuration stays Skipped with its reason, even if refused entries were stored.

**A phase refused for a policy or input reason that also left other targets without a result reads Incomplete,
not Skipped.** When the phase's recorded detail says that other targets were tried and gave no result (for
example one SAML target refused by the internal-target guard while another did not answer), the card reads
Incomplete and the note gives the reason, then "; 1 other target gave no result" or "; {n} other targets gave
no result". A phase refused as a whole (every target refused for the same reason) and a phase whose only
entries were refused as invalid configuration (never probed) stay Skipped. The other-targets count never
includes entries refused as invalid configuration.

A healthy AD CS card reads Info only with one finding: the scanner records the INFO finding "AD CS
escalation checks not observable over LDAP" (see §5) for classes LDAP cannot show, so the card counts one
finding and none above INFO.

**What a segment filter does to the cards.** With `?segment=` the findings and the counts of checks that did
not finish follow the segment, but the phase record ("Ran", "Skipped", "Failed") describes the whole scan.
A segment card can therefore combine the two scopes: it can read Incomplete from a scan-wide phase that
failed although the segment's own rows are complete. A pushed sensor scan has no phase record, so there
only the count of failed checks is known.

**The API field.** `GET /api/scan/latest` has an additive, optional `identity_checks` list. Each item is
`{protocol, incomplete_count}` for one of KERBEROS, SAML, JWT, DNSSEC, SMIME and ADCS, and a protocol
with no unfinished check is left out. It holds fixed protocol names and integers only, never row text.
`quantum_risk_class` (§32.3) is the other additive field, on `findings` and `identity_findings`.
`docs/api-reference.md` does not exist yet, so these fields are described here only.

### 32.2 Findings page: protocol filter and scan notices

The protocol filter has one definition, `src/dashboard/src/lib/finding-protocols.json`, which the page and
a repository test both read. The test derives every protocol the scanners can store and the derivers can
emit from the code and fails when one has no option. The options are always listed, in this order:

- All Protocols
- Network: TLS, SSH, HTTP, Unknown service
- Identity: Kerberos, SAML/OIDC, JWT/JWKS, Bearer tokens, DNSSEC, S/MIME, AD CS
- Messaging: Email, Brokers
- Applications: API specification, REST fuzzing, Containers, Source code, Code signing
- Cloud and data: AWS, Azure, Google Cloud, Kubernetes, Vault, Databases, Object storage
- Scan: Scan notices, Other

Other catches a finding whose protocol is blank, missing or not in the list, so no finding is reachable
only under All Protocols. An option with no rows gives the normal empty state: "No findings match the
filters." When a protocol is selected the row adds a second sentence: "A protocol with no findings may not
have been scanned." With only a search text, a severity or a segment set, the row has the first sentence
alone, because the second is about a protocol. A screen reader hears "{n} findings match the filters." (or
"1 finding matches the filters.") when a filter, severity or search is set.

**Scan notices** holds the rows whose protocol is ADVISORY or ERROR. That includes the failed SAML and JWT
targets, and the finding "JWKS fetched with TLS certificate verification disabled" (stored as an ADVISORY
row). A failed identity target therefore does not show under the SAML/OIDC or JWT/JWKS options.
The KUBERNETES option and source word is shared by two connectors; the row does not say which wrote it
(tracked in the ledger).

### 32.3 Quantum Risk class, drawer and Source column

Every finding has `quantum_risk_class`: Vulnerable, At Risk, or null. The server sets it in the same
statement as the `quantum_risk` sentence, so the badge never depends on matching text. Vulnerable is an RSA,
elliptic-curve (ECDSA, Ed25519, Ed448 or bare EC), Diffie-Hellman or DSA finding. At Risk is a broken or weak primitive that is a risk today:
a weak signature hash (MD5, SHA-1), broken or export-grade ciphers (RC4, DES, 3DES) and weak key exchange.
A finding has no class when its text says it is not a quantum risk (a NULL or anonymous cipher suite, an
expiring code-signing certificate), for a finding about checks that were not completed, and for findings
that use the fallback sentence. The one exception is the certificate-key finding "TLS certificate uses
quantum-vulnerable {algorithm} key": its builder has already decided the key is quantum-vulnerable, so an
Ed25519, Ed448, DSA or bare EC key finding carries the class Vulnerable although an Ed25519, Ed448 or EC
finding keeps the fallback sentence as its text. The sentence, recommendation, severity, keys and score are
unchanged. (The evaluator's LOW finding "TLS certificate uses a weak signature hash" for a self-signed
certificate has no class in the report data while the dashboard shows At Risk; nothing reads the report
value.) The Quantum Risk column then shows a dash with the hidden words "No class".
The page can show a Safe class if a server sends one; no finding carries it today. The column sorts
Vulnerable, At Risk, Safe, none.

The drawer shows the class word and, under it, the long sentence (the line "Algorithm classified as" is gone).
`/print` and the HTML report keep showing the sentence as text, so an At Risk finding whose sentence is empty
shows a dash there although the dashboard badge reads At Risk, and the drawer shows only the class word for
such a finding, with no sentence under it (both tracked in the ledger).

The Source column names the scanner that produced the row, for every finding including rows with a scan error
and email, broker, code-signing, bearer-token and container findings, which used to show TLS or nothing.
Labels come from the same file as the filter: TLS, SSH, Service detection, Kerberos, SAML/OIDC, JWT/JWKS,
DNSSEC, S/MIME, AD CS, Bearer tokens, Email, Brokers, API specification, REST fuzzing, Containers, Source code,
Code signing, AWS, Azure, Google Cloud, Kubernetes, Vault, Databases, Object storage and Scan run. A blank
source reads "Not recorded". An ADVISORY or ERROR row takes the source of the scanner it names, else
Scan run. A finding titled "TLS handshake blocked assessment" can sit on an HTTP row; it then shows Service
detection as its source beside the TLS protocol option. The Findings search also matches the class word and the source label.
The findings JSON file does not contain `quantum_risk_class`, and `source` for these rows is set in the
dashboard adapter only, so the file and every key stay byte-identical.

### 32.4 Data in Motion tab

The tab agrees with the Findings list for the rows it shares. Each table has a Finding column (the title)
after Protocol. A broker row's severity badge sits in the Protocol column, where the row used to read OK
for anything that was not plaintext; the last column is still Status (the PLAINTEXT and cloud markers). Beside each broker family title a pill reads "Worst: HIGH" (or the worst severity of its
rows), and rows are sorted by severity. The old pills "OK" and "AT RISK" are gone.

- A weak-suite verdict is HIGH on the tab as in Findings, for a broker row and for a mail row, also on port
  25, with the evaluator's own text. It is tested before every exclusion, also when a fallback marker is set.
- Non-PFS mail is MEDIUM (it used to be LOW), as in Findings.
- A broker or mail row with no TLS version and no weak suite reads INFO "{protocol} TLS not confirmed" with
  "No TLS session was recorded on the {protocol} probe of port {port}." and, when the row has a scan error, "The
  scan recorded an error for this endpoint; see the scan log." It never reads "is using TLS".
- Rows Findings does not have: the tab still lists every clean TLS endpoint it saw (LOW), a TLS-not-confirmed
  row without a scan error, and a broker on TLS 1.0 or 1.1, which is HIGH on the tab while no finding exists for
  it. A mail server on TLS 1.0 or 1.1 with sound suites has no finding and is LOW on the tab. These gaps are
  ledger rows, not changes.
- Rows left out, as before: a mail probe nobody answered and a broker row marked as a failed sslyze call
  with no TLS version, unless a weak verdict is stored.
- The Cipher Suite column shows the suite the server negotiated, which can be a strong one on a weak-suite
  row; the weak suites are named in the row's description. A suite name wraps only after an underscore
  (`TLS_RSA_WITH_` then `AES_128_CBC_SHA`), never inside a word, and it still copies as one name.

### 32.5 QRAMM: state per practice area

A practice area with no answered question is Not assessed even when other areas of its dimension have
answers, on the Compliance Map, in the API's compliance-map rows and on `/print`. An area with an answer
keeps the earlier rules, including Stale. The server decides it before staleness, so the three surfaces
agree. A Not assessed row shows "—" for its scores and is left out of the framework counts, so a framework
row's four counts (Scanner-measured, Self-assessed, Not assessed, Stale) add up to the 12 practice areas.
`/print` reads a dimension's state from all of its rows, not the first. The footnote now reads: "CVI rows
are measured from QUIRK scanner evidence; SGRM, DPE and ITR rows show self-assessed answers; any practice
area with no answered question reads "Not assessed"."

**An unanswered area counts as 0 in its dimension's score.** This is the existing rule (a dimension scores
as its weakest practice area), kept on purpose; no QRAMM score, overall or maturity moved. Where a score is
shown while an area is unanswered, one sentence says so on the Scorecard, the Compliance Map and `/print`:
"Unanswered practice areas count as 0 and set their dimension's score to 0: 1.2, 1.3, 3.2, 3.3." It names
the areas of dimensions that have a score, leaves out stale dimensions and wholly unanswered ones, and is
not shown when every area is answered or the zero comes from the answers. A fully answered area can
therefore print relevance 0.00 beside an unanswered area of its dimension.

**No report file shows QRAMM.** The HTML, PDF, DOCX and markdown reports and the JSON findings file contain
no QRAMM assessment (`quirk qramm status` prints only the freshness of the QRAMM model). The change covers
the API, the Compliance Map, the Scorecard and `/print`.

### 32.6 Executive counts, and what did not move

The Executive page's exposure sentence now counts findings by `quantum_risk_class` instead of searching
the sentence for the words "vuln" and "risk". The counts change; the score does not. On the project's 171
fixture families (191 findings on the dashboard):

| | harvest-now | at risk | findings |
|---|---|---|---|
| before | 61 | 5 | 191 |
| after | 67 | 18 | 191 |

28 of the 171 families change a count. DSA findings are now counted as harvest-now (+3), and so are the
certificate-key findings for Ed25519, Ed448 and bare EC keys (+3). NULL and anonymous
suites and code-signing expiry, whose text contains the word "risk" but which are not a quantum risk, are no
longer counted as at risk, and weak hashes, broken ciphers and Kerberos weak encryption types (SHA-1, MD5,
RC4, DES, 3DES) are counted as at risk, which the old word match missed. The sentence reads, for example,
"2 of your 4 findings are harvest-now risks, protected by classical crypto that a quantum computer could
break later. Another 1 is at risk: it uses a hash, cipher or key exchange that is already weak today." and,
with no harvest-now finding, "2 of your 3 findings are at risk: ... No finding is classed as a harvest-now
risk." When no finding in the data carries the class field at all (a response from a server older than this
version), the page says only "{n} findings across the inventory." and does not claim that nothing is classed.

**After the upgrade, the Executive counts, the badges and the Data in Motion severities can change with no
change in the estate. No score moved:** every readiness score, subscore, driver, finding key, ticket
fingerprint, closure key and the findings JSON bytes are identical before and after, measured on the 171
families and three estates (2259 equality checks, none outside the listed label differences).

### 32.7 Colours

The dashboard's label badges (identity card labels, the risk class badge, severity badges) keep their colour
on hover; before, hover drew the badge at 80 percent opacity over the card, which dropped the contrast of
its text below 4.5:1 for some labels. On `/print` the HIGH label and the Safe chip use dark text on their orange and green (contrast 2.8:1
and 2.3:1 before, 7.5:1 and 9.2:1 now). In the HTML and PDF report four colour values changed and
nothing else: the CRITICAL badge background `#d32f2f`, HIGH and LOW badge text `#111` and INFO badge text `#fff`
(contrast measured in a browser: CRITICAL 4.23 to 4.98, HIGH 2.70 to 6.98, LOW 2.74 to 6.88, INFO 4.05 to 5.50).
Report text, structure and data are unchanged.
