"""DNSSEC scanner module — queries DNSKEY/DS records and classifies algorithms per RFC 8624/9905."""

import ipaddress
import json
import logging
import time
from datetime import datetime, timezone

try:
    import dns.exception
    import dns.message
    import dns.query
    import dns.rcode
    import dns.rdatatype
    import dns.resolver
    import dns.dnssec
    import dns.flags
    DNSPYTHON_AVAILABLE = True
except ImportError:
    DNSPYTHON_AVAILABLE = False

from quirk.models import CryptoEndpoint
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_UNEXPECTED_RESPONSE,
    OUTCOME_UNREACHABLE,
    TargetOutcomeContractError,
)
from quirk.util.safe_exc import safe_str

# Module-level logger (Phase 71 WR-07)
logger = logging.getLogger(__name__)

# DNSKEY algorithm minimum public-key byte lengths per RFC 4034/6605/8080 (Phase 71 WR-07 / D-11).
# RSA family (5, 7, 8, 10) require at least the encoding header (exp-len byte + 1-byte exp + 1 modulus byte) = 3
# practical floor 5 to guard against truncation in the multi-byte exp-len form.
# Fixed-size algorithms come straight from their RFCs.
_DNSKEY_MIN_BYTES: dict = {
    1:  5,    # RSAMD5 (RFC 4034 §2.1.5 — same RFC 3110 encoding floor as RSA-SHA1)
    5:  5,    # RSASHA1
    7:  5,    # RSASHA1-NSEC3-SHA1
    8:  5,    # RSASHA256
    10: 5,    # RSASHA512
    13: 64,   # ECDSA P-256 / SHA-256 (RFC 6605 §4 — uncompressed X||Y, 32+32 bytes)
    14: 96,   # ECDSA P-384 / SHA-384 (RFC 6605 §4 — uncompressed X||Y, 48+48 bytes)
    15: 32,   # Ed25519 (RFC 8080 §3)
    16: 57,   # Ed448   (RFC 8080 §3)
}

# DNSSEC algorithm severity map per RFC 8624/9905 (D-04)
# Maps algorithm number -> (name, severity)
# CRITICAL: SHA-1 / MD5 / DSA / GOST based algorithms
# HIGH: RSA-only algorithms (quantum-vulnerable)
# SAFE: ECDSA / EdDSA algorithms that RFC 8624 recommends for signing. "SAFE"
#       is an operational (RFC 8624) rating only and never means quantum-safe:
#       ECDSA and EdDSA are Shor-breakable, and the CBOM classifier
#       (quirk/cbom/classifier.py) rates every DNSSEC public-key algorithm
#       quantum-vulnerable (NIST level 0, Phase 255 D-04).
DNSSEC_ALG_MAP: dict = {
    1:  ("RSAMD5",              "CRITICAL"),
    3:  ("DSA",                 "CRITICAL"),
    5:  ("RSASHA1",             "CRITICAL"),
    6:  ("DSA-NSEC3-SHA1",      "CRITICAL"),
    7:  ("RSASHA1-NSEC3-SHA1",  "CRITICAL"),
    8:  ("RSASHA256",           "HIGH"),
    9:  ("Reserved",            "HIGH"),       # IANA Reserved per RFC 8624 — closes scanners-protocol/IN-02 (Phase 77 D-02)
    10: ("RSASHA512",           "HIGH"),
    11: ("Reserved",            "HIGH"),       # IANA Reserved per RFC 8624
    12: ("ECC-GOST",            "CRITICAL"),
    13: ("ECDSAP256SHA256",     "SAFE"),
    14: ("ECDSAP384SHA384",     "SAFE"),
    15: ("ED25519",             "SAFE"),
    16: ("ED448",               "SAFE"),
}


# 276 D-08: name resolution plus every DNSKEY query end by this share of the one
# per-domain deadline, so silent nameservers cannot starve the NSEC and DS checks
# that follow. No config key: the share is fixed.
_DNSKEY_STAGE_SHARE = 0.6
# 276 D-08: the part of that stage name resolution may use. The other half is
# always kept for the DNSKEY queries, so one dead nameserver name cannot use it up.
_RESOLVE_SHARE_OF_STAGE = 0.5


def _address_key(address: str):
    """Sort key for nameserver addresses: IPv4 before IPv6, numeric within a
    family, and anything that is not an IP literal (a resolver host name) last."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return (2, 0, address)
    return (ip.version, int(ip), "")


def _parse_resolver(resolver: str):
    """Parse a ``host:port`` resolver string into a ``(host, port)`` tuple.

    Returns ``(host, 53)`` if *resolver* is ``None`` or empty, and
    ``(host, int(port))`` otherwise.  Supports IPv4 addresses and plain
    hostnames only (no IPv6 bracket notation required for lab use).
    """
    if not resolver:
        return None, 53
    if ":" in resolver:
        host, port_str = resolver.rsplit(":", 1)
        try:
            return host, int(port_str)
        except ValueError:
            return resolver, 53
    return resolver, 53


def _remaining(deadline: float) -> float:
    """Seconds left before the monotonic *deadline*.

    Raises ``dns.exception.Timeout`` once the budget is spent, so an exhausted
    per-domain budget is classified exactly like a query timeout (249-01 D-02).
    """
    left = deadline - time.monotonic()
    if left <= 0:
        raise dns.exception.Timeout()
    return left


def _resolve_ns(domain: str, timeout: int, resolver: str = None, diag: dict = None) -> list:
    """Resolve authoritative nameserver IPs for a domain.

    When *resolver* is set (``host:port`` string), queries that specific
    resolver directly instead of the system resolver — required for lab
    bind9 instances that listen on a non-standard port (e.g. 15353).

    Returns list of NS IP strings.  Returns [] on any failure.

    *diag* (optional dict) is an out-parameter for outcome recording: it gets
    ``kind`` (answered / unreachable) and ``detail`` describing whether any DNS
    server actually replied.
    """
    if diag is None:
        diag = {}
    resolver_host, resolver_port = _parse_resolver(resolver)
    # 249-01 D-02: *timeout* bounds the whole NS + per-NS A resolution, not
    # each query, so a hostile NS fan-out cannot multiply the budget.
    deadline = time.monotonic() + timeout
    try:
        if resolver_host:
            # Query the custom resolver directly for NS records
            request = dns.message.make_query(domain, dns.rdatatype.NS)
            result = dns.query.udp_with_fallback(
                request, resolver_host, port=resolver_port,
                timeout=_remaining(deadline),
            )
            if isinstance(result, tuple):
                result = result[0]
            diag["kind"] = OUTCOME_ANSWERED
            ns_names = []
            for rrset in result.answer:
                if rrset.rdtype == dns.rdatatype.NS:
                    for rdata in rrset:
                        ns_names.append(str(rdata.target))
            if not ns_names:
                # 257 review R3-WR-01 (A-04): a name with no NS records is not
                # a zone apex. Do not fall back to the resolver below: a
                # recursive resolver answers NOERROR-empty for any non-apex
                # name, which the AA waiver would turn into a false unsigned
                # zone. Same shape as the direct path (D-03).
                rcode = result.rcode()
                if rcode not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
                    # LEDGER 261208-dnssec-resolver-servfail-ns-silently-answered:
                    # SERVFAIL / REFUSED says nothing about the name's NS
                    # records. Record an unanswered target (D-35), as the
                    # direct path does via NoNameservers, instead of an answer.
                    diag["kind"] = OUTCOME_UNEXPECTED_RESPONSE
                    diag["detail"] = (
                        f"resolver answered {dns.rcode.to_text(rcode)} to the NS query"
                    )
                    return []
                diag["detail"] = (
                    "nxdomain" if rcode == dns.rcode.NXDOMAIN else "no-ns-answer"
                )
                return []
            # Resolve each NS name via the same custom resolver
            ips = []
            # 276 D-07/D-08: sorted names, so a budget cut drops the same names
            # whatever order the answer came in; each lookup gets the time left
            # divided by the names not yet looked up, so a dead name costs only
            # its own share.
            ns_names = sorted(ns_names)
            for index, ns_name in enumerate(ns_names):
                if deadline - time.monotonic() <= 0:
                    break  # budget gone: keep the NS IPs already resolved
                try:
                    a_request = dns.message.make_query(ns_name, dns.rdatatype.A)
                    a_result = dns.query.udp_with_fallback(
                        a_request, resolver_host, port=resolver_port,
                        timeout=_remaining(deadline) / (len(ns_names) - index),
                    )
                    if isinstance(a_result, tuple):
                        a_result = a_result[0]
                    for rrset in a_result.answer:
                        if rrset.rdtype == dns.rdatatype.A:
                            for a_rdata in rrset:
                                ips.append(a_rdata.address)
                except Exception:
                    pass
            # Fall back to using the resolver host itself as the NS IP when
            # the zone HAS NS records but none of their names resolved — lab
            # bind9 is authoritative for the zone, so direct queries to it
            # work even without A glue.
            if not ips and resolver_host:
                ips = [resolver_host]
            return ips
        else:
            ns_answer = dns.resolver.resolve(domain, "NS", lifetime=_remaining(deadline))
            diag["kind"] = OUTCOME_ANSWERED
            ips = []
            # 276 D-07/D-08: sorted names and a per-name share of the time left
            # (see the resolver path above).
            ns_names = sorted(str(rdata.target) for rdata in ns_answer)
            for index, ns_name in enumerate(ns_names):
                if deadline - time.monotonic() <= 0:
                    break  # budget gone: keep the NS IPs already resolved
                try:
                    a_answer = dns.resolver.resolve(
                        ns_name, "A",
                        lifetime=_remaining(deadline) / (len(ns_names) - index),
                    )
                    for a_rdata in a_answer:
                        ips.append(a_rdata.address)
                except Exception:
                    pass
            return ips
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer) as exc:
        # The resolver spoke: NXDOMAIN / no NS is a protocol answer (D-03).
        diag["kind"] = OUTCOME_ANSWERED
        diag["detail"] = "nxdomain" if isinstance(exc, dns.resolver.NXDOMAIN) else "no-ns-answer"
        return []
    except Exception as exc:
        diag["kind"] = OUTCOME_UNREACHABLE
        diag["detail"] = safe_str(exc)
        return []


def _query_rrset(domain: str, rdtype, ns_ip: str, timeout: int, ns_port: int = 53):
    """Query a specific RR type from an authoritative nameserver.

    Creates a query with DO bit (want_dnssec=True) and clears RD flag so
    authoritative servers respond without recursion refusal.

    *ns_port* defaults to 53 but can be overridden for lab resolvers on
    non-standard ports (e.g. bind9-dnssec on 15353).

    Returns the DNS response message, or None on failure.
    """
    try:
        request = dns.message.make_query(domain, rdtype, want_dnssec=True)
        request.flags &= ~dns.flags.RD
        result = dns.query.udp_with_fallback(
            request, ns_ip, port=ns_port, timeout=timeout,
        )
        # Real dnspython returns (response, used_tcp) tuple; mocks may return response directly
        if isinstance(result, tuple):
            return result[0]
        return result
    except Exception:
        return None


def _parse_dnskeys(dnskey_rrset) -> list:
    """Parse DNSKEY rrset into a list of dicts with flags, alg, tag, key_size, role.

    Each dict: {"flags": int, "alg": int, "tag": int, "key_size": int|None, "role": str}
    """
    keys = []
    for rdata in dnskey_rrset:
        alg_num = int(rdata.algorithm)
        key_tag = dns.dnssec.key_id(rdata)
        role = "KSK" if (rdata.flags & 0x0001) else "ZSK"

        # Phase 71 WR-07 (D-11): bound key_bytes length against the algorithm-specific
        # minimum BEFORE any subscript access. Malformed/truncated records log a WARNING
        # and are skipped so DNSSEC scans degrade gracefully rather than aborting.
        key_bytes = rdata.key
        min_len = _DNSKEY_MIN_BYTES.get(alg_num, 1)
        if len(key_bytes) < min_len:
            logger.warning(
                "DNSKEY (alg %d) too short: %d bytes < %d; skipping",
                alg_num, len(key_bytes), min_len,
            )
            continue

        # RSA algorithms: parse RFC 3110 format to extract modulus length
        key_size = None
        if alg_num in (1, 5, 7, 8, 10):
            try:
                if key_bytes[0] == 0:
                    if len(key_bytes) < 3:
                        raise ValueError("RSA multi-byte exponent length header truncated")
                    exp_len = (key_bytes[1] << 8) | key_bytes[2]
                    modulus_start = 3 + exp_len
                else:
                    exp_len = key_bytes[0]
                    modulus_start = 1 + exp_len
                if modulus_start >= len(key_bytes):
                    raise ValueError("RSA modulus offset past key_bytes end")
                key_size = (len(key_bytes) - modulus_start) * 8
            except Exception as exc:
                logger.warning(
                    "DNSKEY RSA (alg %d) modulus parse failed: %s",
                    alg_num, exc,
                )
                key_size = None

        keys.append({
            "flags": int(rdata.flags),
            "alg": alg_num,
            "tag": key_tag,
            "key_size": key_size,
            "role": role,
        })
    return keys


def _parse_ds_records(ds_rrset) -> list:
    """Parse DS rrset into a list of dicts with key_tag, algorithm, digest_type.

    Each dict: {"key_tag": int, "algorithm": int, "digest_type": int}
    """
    return [
        {
            "key_tag": rdata.key_tag,
            "algorithm": int(rdata.algorithm),
            "digest_type": rdata.digest_type,
        }
        for rdata in ds_rrset
    ]


def _check_chain(dnskeys: list, ds_records: list) -> bool:
    """Check whether any DS record matches a DNSKEY by key_tag.

    Returns True if chain is valid (at least one matching key_tag found).
    Returns False if chain is broken (no DS matches any DNSKEY).
    """
    dnskey_tags = {d["tag"] for d in dnskeys}
    ds_tags = {ds["key_tag"] for ds in ds_records}
    return bool(dnskey_tags & ds_tags)


def _detect_nsec_type(domain: str, ns_ip: str, timeout: int, ns_port: int = 53):
    """Detect NSEC vs NSEC3 by sending NXDOMAIN probe query and inspecting authority section.

    Returns "NSEC", "NSEC3", or None if neither found.
    """
    try:
        probe_domain = f"_quirk_probe_.{domain}"
        response = _query_rrset(probe_domain, dns.rdatatype.A, ns_ip, timeout, ns_port=ns_port)
        if response is None:
            return None
        for rrset in response.authority:
            if rrset.rdtype == dns.rdatatype.NSEC:   # 47
                return "NSEC"
            if rrset.rdtype == dns.rdatatype.NSEC3:  # 50
                return "NSEC3"
        return None
    except Exception:
        return None


def _scan_domain(domain: str, timeout: int, logger, session_start=None, resolver: str = None, outcomes=None) -> list:
    """Scan a single domain for DNSSEC posture.

    *resolver* is an optional ``host:port`` string.  When set, all DNS
    queries (NS resolution + RR queries) are sent to that specific resolver
    instead of the system resolver.  Required for lab bind9 instances on
    non-standard ports (e.g. 127.0.0.1:15353).

    Returns list of CryptoEndpoint objects for this domain.
    """
    resolver_host, resolver_port = _parse_resolver(resolver)
    # 249-01 D-02: one deadline for every query this domain issues.
    started = time.monotonic()
    deadline = started + timeout
    # 276 D-08: name resolution and the DNSKEY queries end by a fixed share of
    # it; name resolution may use half of that stage.
    stage_timeout = timeout * _DNSKEY_STAGE_SHARE
    stage_deadline = started + stage_timeout
    resolve_timeout = stage_timeout * _RESOLVE_SHARE_OF_STAGE

    def _left():
        """Remaining budget, or None when it is spent (treated as a silent server)."""
        try:
            return _remaining(deadline)
        except dns.exception.Timeout:
            return None

    def _stage_left():
        """Remaining DNSKEY-stage budget, or None when it is spent."""
        left = stage_deadline - time.monotonic()
        return left if left > 0 else None

    if outcomes is None:
        ns_ips = _resolve_ns(domain, resolve_timeout, resolver=resolver)
    else:
        diag: dict = {}
        ns_ips = _resolve_ns(domain, resolve_timeout, resolver=resolver, diag=diag)
        kind = diag.get("kind", OUTCOME_ANSWERED if ns_ips else OUTCOME_UNREACHABLE)
        detail = diag.get("detail", "" if kind == OUTCOME_ANSWERED else "ns-resolution-failed")
        if not ns_ips:
            if kind == OUTCOME_ANSWERED and detail not in ("nxdomain", "no-ns-answer"):
                # 235.3 review A-WR-06: the NS RRset came back but no NS name
                # resolved to an address, so no authoritative server was asked.
                kind = OUTCOME_UNREACHABLE
                detail = "authoritative nameserver addresses did not resolve"
            # NXDOMAIN / no-NS stays answered: a protocol answer about the
            # domain (D-03, deliberate plan-07 design).
            outcomes.record(domain, kind, detail)
        # With NS IPs the outcome is recorded after the DNSKEY query below:
        # the DNSSEC data comes from the authoritative server, not the
        # recursive resolver that returned the NS RRset.
    if not ns_ips:
        if logger:
            logger.warning("DNSSEC: could not resolve NS for %s", domain)
        return []

    # 276 D-07 (replaces the 257 "first authoritative answer decides" rule):
    # every distinct nameserver address is asked, in sorted address order, each
    # with an equal slice of the DNSKEY stage fixed before the first query, so
    # the verdict is a function of the set of servers, not their order. A silent
    # server, a non-NOERROR rcode (D-35) or a NOERROR answer without the AA flag
    # (a referral, lame or stale server) is not an authoritative answer. Any
    # authoritative answer carrying a DNSKEY makes the zone signed and the keys
    # of all such answers are merged; the zone is unsigned only when every
    # authoritative answer lacks a DNSKEY. With no authoritative answer at all
    # the zone is an unanswered target with no row (D-35's shape). Servers that
    # disagree are recorded as ns_disagreement and logged, never a finding.
    #
    # 257 review R2-WR-01: AA is waived only for a query that actually went to
    # the configured resolver (``_resolve_ns`` falls back to the resolver host
    # when no NS address resolved). That answer is resolver-trusting: a
    # recursive resolver never sets AA. A query to a zone's own nameserver
    # needs AA whether or not a resolver is configured.
    addresses = sorted(set(ns_ips), key=_address_key)
    slice_seconds = (_stage_left() or 0) / len(addresses)
    signed_ips = []          # authoritative answers carrying a DNSKEY
    unsigned_ips = []        # authoritative answers without one
    key_sets = {}            # address -> frozenset of (flags, alg, tag)
    merged_keys = {}         # (flags, alg, tag) -> key dict
    first_signed_response = None
    failure_kind = OUTCOME_UNREACHABLE
    failure_detail = ""
    for candidate_ip in addresses:
        _t = _stage_left()
        if not _t:
            break  # a server reached with no stage time left is not answering
        response = _query_rrset(
            domain, dns.rdatatype.DNSKEY, candidate_ip, min(slice_seconds, _t),
            ns_port=resolver_port,
        )
        if response is None:
            # 235.3 review A-WR-06: a silent server is not an answer.
            if failure_kind == OUTCOME_UNREACHABLE and not failure_detail:
                failure_detail = (
                    f"authoritative nameserver {candidate_ip} did not answer the DNSKEY query"
                )
            continue
        rc = response.rcode()
        if rc != dns.rcode.NOERROR:
            # Phase 257 SCORE-25 (D-35): only NOERROR can mean "unsigned".
            failure_kind = OUTCOME_UNEXPECTED_RESPONSE
            failure_detail = (
                f"authoritative nameserver {candidate_ip} answered "
                f"{dns.rcode.to_text(rc)} to the DNSKEY query"
            )
            continue
        queried_resolver = bool(resolver_host) and candidate_ip == resolver_host
        if not queried_resolver and not (response.flags & dns.flags.AA):
            failure_kind = OUTCOME_UNEXPECTED_RESPONSE
            failure_detail = (
                f"nameserver {candidate_ip} answered the DNSKEY query "
                "non-authoritatively (NOERROR, AA flag clear)"
            )
            continue
        dnskey_rrset = None
        for rrset in response.answer:
            if rrset.rdtype == dns.rdatatype.DNSKEY:
                dnskey_rrset = rrset
                break
        if dnskey_rrset is None:
            unsigned_ips.append(candidate_ip)
            continue
        signed_ips.append(candidate_ip)
        if first_signed_response is None:
            first_signed_response = response
        keys = _parse_dnskeys(dnskey_rrset)
        key_sets[candidate_ip] = frozenset((k["flags"], k["alg"], k["tag"]) for k in keys)
        for key in keys:
            merged_keys.setdefault((key["flags"], key["alg"], key["tag"]), key)

    if not signed_ips and not unsigned_ips:
        if not failure_detail:
            failure_detail = (
                f"authoritative nameserver {addresses[0]} did not answer the DNSKEY query"
            )
        if len(addresses) > 1:
            failure_detail += f" (no authoritative answer from {len(addresses)} nameservers)"
        if outcomes is not None:
            outcomes.record(domain, failure_kind, failure_detail)
        if logger:
            logger.warning(
                "DNSSEC: no authoritative DNSKEY answer for %s: %s", domain, failure_detail,
            )
        return []

    ns_ip = signed_ips[0] if signed_ips else unsigned_ips[0]
    dnskey_response = first_signed_response

    ns_disagreement = None
    if (signed_ips and unsigned_ips) or len(set(key_sets.values())) > 1:
        ns_disagreement = {
            "signed": list(signed_ips),
            "unsigned": list(unsigned_ips),
            "key_sets_differ": len(set(key_sets.values())) > 1,
        }
        if logger:
            logger.warning(
                "DNSSEC: nameservers for %s disagree: signed=%s unsigned=%s key_sets_differ=%s",
                domain, ns_disagreement["signed"], ns_disagreement["unsigned"],
                ns_disagreement["key_sets_differ"],
            )

    if outcomes is not None:
        outcomes.record(domain, OUTCOME_ANSWERED)

    now = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)

    # Unsigned zone — every authoritative answer lacks a DNSKEY
    if not signed_ips:
        scan_dict = {
            "domain": domain,
            "ns_queried": ns_ip,
            "signed": False,
            "dnskeys": [],
            "ds_records": [],
            "nsec_type": None,
            "chain_valid": None,
            "ns_disagreement": ns_disagreement,
        }
        return [CryptoEndpoint(
            host=domain,
            port=resolver_port,
            protocol="DNSSEC",
            cert_pubkey_alg="NONE",
            cert_pubkey_size=None,
            dnssec_scan_json=json.dumps(scan_dict),
            service_detail="unsigned-zone",
            scanned_at=now,
        )]

    # Signed zone — keys merged across the signed answers, sorted
    dnskeys = [merged_keys[k] for k in sorted(merged_keys)]

    # Detect NSEC type
    _t = _left()
    nsec_type = (
        _detect_nsec_type(domain, ns_ip, _t, ns_port=resolver_port) if _t else None
    )

    # Query DS records — may be in the same response or separate
    ds_records = []
    if dnskey_response:
        for rrset in dnskey_response.answer:
            if rrset.rdtype == dns.rdatatype.DS:
                ds_records = _parse_ds_records(rrset)
                break

    if not ds_records:
        _t = _left()
        ds_response = (
            _query_rrset(domain, dns.rdatatype.DS, ns_ip, _t, ns_port=resolver_port)
            if _t else None
        )
        if ds_response:
            for rrset in ds_response.answer:
                if rrset.rdtype == dns.rdatatype.DS:
                    ds_records = _parse_ds_records(rrset)
                    break

    chain_valid = _check_chain(dnskeys, ds_records) if ds_records else None

    scan_dict = {
        "domain": domain,
        "ns_queried": ns_ip,
        "signed": True,
        "dnskeys": dnskeys,
        "ds_records": ds_records,
        "nsec_type": nsec_type,
        "chain_valid": chain_valid,
        "ns_disagreement": ns_disagreement,
    }

    endpoints = []

    # One CryptoEndpoint per DNSKEY
    for key in dnskeys:
        alg_name, _severity = DNSSEC_ALG_MAP.get(key["alg"], (f"UNKNOWN-{key['alg']}", "HIGH"))
        endpoints.append(CryptoEndpoint(
            host=domain,
            port=resolver_port,
            protocol="DNSSEC",
            cert_pubkey_alg=alg_name,
            cert_pubkey_size=key["key_size"],
            service_detail=f"dnskey:tag={key['tag']}:role={key['role']}",
            dnssec_scan_json=json.dumps(scan_dict),
            scanned_at=now,
        ))

    # NSEC exposure finding
    if nsec_type == "NSEC":
        endpoints.append(CryptoEndpoint(
            host=domain,
            port=resolver_port,
            protocol="DNSSEC",
            cert_pubkey_alg="NSEC",
            cert_pubkey_size=None,
            service_detail="nsec-exposure",
            dnssec_scan_json=json.dumps(scan_dict),
            scanned_at=now,
        ))

    # DS chain broken finding
    if chain_valid is False:
        endpoints.append(CryptoEndpoint(
            host=domain,
            port=resolver_port,
            protocol="DNSSEC",
            cert_pubkey_alg="DS-MISMATCH",
            cert_pubkey_size=None,
            service_detail="ds-chain-broken",
            dnssec_scan_json=json.dumps(scan_dict),
            scanned_at=now,
        ))

    # DS SHA-1 digest finding
    for ds in ds_records:
        if ds["digest_type"] == 1:
            endpoints.append(CryptoEndpoint(
                host=domain,
                port=resolver_port,
                protocol="DNSSEC",
                cert_pubkey_alg="SHA1-DS",
                cert_pubkey_size=None,
                service_detail="sha1-ds-digest",
                dnssec_scan_json=json.dumps(scan_dict),
                scanned_at=now,
            ))

    return endpoints


def scan_dnssec_targets(
    targets: list,
    timeout: int = 10,
    logger=None,
    session_start=None,
    resolver: str = None,
    *,
    outcomes=None,
) -> list:
    """Scan DNSSEC posture for a list of domain targets.

    *resolver* is an optional ``host:port`` string.  When set, all DNS
    queries bypass the system resolver and go directly to the specified
    host and port.  This is required for lab bind9 instances that listen
    on non-standard ports (e.g. ``127.0.0.1:15353``).

    Returns list of CryptoEndpoint objects — one per DNSKEY record found, plus
    additional entries for unsigned zones, NSEC exposure, and DS chain breaks.

    Degrades gracefully if dnspython is not installed (returns empty list).
    """
    if not DNSPYTHON_AVAILABLE:
        if logger:
            logger.warning("dnspython failed to import (a core dependency; reinstall quirk-scanner) — DNSSEC scanning disabled")
        return []

    results = []
    for domain in targets:
        try:
            results.extend(
                _scan_domain(domain, timeout, logger, session_start=session_start,
                             resolver=resolver, outcomes=outcomes)
            )
        except TargetOutcomeContractError:
            raise
        except Exception as exc:
            if outcomes is not None and str(domain) not in outcomes.items:
                outcomes.record(domain, OUTCOME_UNREACHABLE, safe_str(exc), extra=True)
            if logger:
                logger.warning("DNSSEC scan failed for %s: %s", domain, exc)
    return results
