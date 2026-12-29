"""DNSSEC scanner module — queries DNSKEY/DS records and classifies algorithms per RFC 8624/9905."""

import ipaddress
import json
import logging
import re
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
    import dns.name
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
# 276 D-08: the NSEC probe may use this share of the time left after the DNSKEY
# stage, split in equal halves over at most _NSEC_TRIES servers, so a silent first
# server leaves the second a full try and the DS stage always keeps the rest.
_NSEC_STAGE_SHARE = 0.5
_NSEC_TRIES = 2
# 276 D-05/D-08: the DS stage is everything left on the domain deadline after the
# NSEC probe. Finding the parent zone's nameservers (the walk up the labels, all
# ancestors together) must end by this share of it; the rest is kept for the DS
# queries, which also get what the walk did not use.
_DS_WALK_SHARE = 0.5
# 276 D-05: each parent server is asked with the time left divided by the
# servers still to ask, but by no more than this, so a long list of parent
# nameservers (a TLD has 13) leaves every one a usable slice.
_DS_MAX_SPLIT = 3
# Longest reason or detail text stored in a not-checked entry.
_REASON_LIMIT = 240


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


class _SystemLookups:
    """System-resolver lookups that reach every configured server (276 D-42).

    dnspython runs one deadline over its whole server list. With a wait per
    server that is long, a silent first server uses up a small slice; with one
    that is short, a working but slow server is lost; and a silent server beside
    a validating one turns the refusal into a timeout. So each server is asked
    by itself with its own share of the lookup's time. The server that answered
    goes first from then on, with most of the time, so a dead one is paid for
    once per zone. The caller's *lifetime* still bounds the whole lookup.
    """

    _KNOWN_GOOD_SHARE = 0.75

    def __init__(self):
        self._resolver = dns.resolver.Resolver()
        self._servers = list(self._resolver.nameservers)
        self._known_good = False

    def lookup(self, name, rdtype, lifetime: float):
        end = time.monotonic() + lifetime
        servers = list(self._servers)
        failures = []
        for index, server in enumerate(servers):
            left = end - time.monotonic()
            if left <= 0:
                break
            asked_after = len(servers) - index
            if index == 0 and self._known_good and asked_after > 1:
                share = left * self._KNOWN_GOOD_SHARE
            else:
                share = left / asked_after
            self._resolver.nameservers = [server]
            try:
                answer = _ask_server(self._resolver, name, rdtype, share)
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                self._prefer(server)     # a server that spoke
                raise
            except Exception as exc:
                failures.append(exc)
                continue
            self._prefer(server)
            return answer
        if not failures:
            raise dns.exception.Timeout()
        raise _joined_failure(failures, lifetime)

    def _prefer(self, server):
        self._servers.remove(server)
        self._servers.insert(0, server)
        self._known_good = True


def _joined_failure(failures: list, lifetime: float) -> Exception:
    """One exception for a lookup no server answered, naming every server."""
    if len(failures) == 1:
        return failures[0]
    errors = []
    for exc in failures:
        errors.extend((getattr(exc, "kwargs", None) or {}).get("errors") or [])
    if not errors:
        return failures[0]
    return dns.resolver.LifetimeTimeout(timeout=lifetime, errors=errors)


def _resolve_unchecked(resolver, name, rdtype, lifetime: float):
    """Lookup with the CD (checking disabled) flag set."""
    resolver.set_flags(dns.flags.RD | dns.flags.CD)
    try:
        return resolver.resolve(name, rdtype, lifetime=lifetime)
    finally:
        resolver.flags = None


def _ask_server(resolver, name, rdtype, lifetime: float):
    """Lookup at one server that still works for a zone with a broken chain.

    276 D-34, D-42: a validating resolver answers SERVFAIL for exactly the zones
    this scanner exists to report. When the server refused (``NoNameservers``)
    it is asked once more with checking disabled, inside the same *lifetime*. If
    that fails too, the first error stands. The answer is used only to find
    nameserver addresses, never as evidence about the zone.
    """
    end = time.monotonic() + lifetime
    try:
        return resolver.resolve(name, rdtype, lifetime=lifetime)
    except dns.resolver.NoNameservers as exc:
        left = end - time.monotonic()
        if left <= 0:
            raise
        try:
            return _resolve_unchecked(resolver, name, rdtype, left)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            raise
        except Exception:
            raise exc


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
            request.flags |= dns.flags.CD  # 276 D-34, see _ask_server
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
            lost, no_address = [], []
            diag["ns_lookup_failed"], diag["ns_no_address"] = lost, no_address
            # 276 D-07/D-08: sorted names, so a budget cut drops the same names
            # whatever order the answer came in; each lookup gets the time left
            # divided by the names not yet looked up, so a dead name costs only
            # its own share.
            ns_names = sorted(ns_names)
            for index, ns_name in enumerate(ns_names):
                if deadline - time.monotonic() <= 0:
                    # budget gone: keep the NS IPs already resolved; the names
                    # not looked up are lost ones (276 D-37)
                    lost.extend(ns_names[index:])
                    diag["ns_no_time"] = ns_names[index:]
                    break
                try:
                    a_request = dns.message.make_query(ns_name, dns.rdatatype.A)
                    a_request.flags |= dns.flags.CD
                    a_result = dns.query.udp_with_fallback(
                        a_request, resolver_host, port=resolver_port,
                        timeout=_remaining(deadline) / (len(ns_names) - index),
                    )
                    if isinstance(a_result, tuple):
                        a_result = a_result[0]
                    a_rcode = a_result.rcode()
                    if a_rcode == dns.rcode.NXDOMAIN:
                        no_address.append(ns_name)       # a stable state
                        continue
                    if a_rcode != dns.rcode.NOERROR:
                        lost.append(ns_name)             # SERVFAIL, REFUSED...
                        continue
                    found = 0
                    for rrset in a_result.answer:
                        if rrset.rdtype == dns.rdatatype.A:
                            for a_rdata in rrset:
                                ips.append(a_rdata.address)
                                found += 1
                    if not found:
                        no_address.append(ns_name)       # no IPv4 address
                except Exception:
                    lost.append(ns_name)
            # Fall back to using the resolver host itself as the NS IP when
            # the zone HAS NS records but none of their names resolved — lab
            # bind9 is authoritative for the zone, so direct queries to it
            # work even without A glue.
            if not ips and resolver_host:
                ips = [resolver_host]
            return ips
        else:
            system = _SystemLookups()
            ns_answer = system.lookup(domain, "NS", _remaining(deadline))
            diag["kind"] = OUTCOME_ANSWERED
            ips = []
            lost, no_address = [], []
            diag["ns_lookup_failed"], diag["ns_no_address"] = lost, no_address
            # 276 D-07/D-08: sorted names and a per-name share of the time left
            # (see the resolver path above).
            ns_names = sorted(str(rdata.target) for rdata in ns_answer)
            for index, ns_name in enumerate(ns_names):
                if deadline - time.monotonic() <= 0:
                    lost.extend(ns_names[index:])
                    diag["ns_no_time"] = ns_names[index:]
                    break  # budget gone: keep the NS IPs already resolved
                try:
                    a_answer = system.lookup(
                        ns_name, "A",
                        _remaining(deadline) / (len(ns_names) - index),
                    )
                    found = 0
                    for a_rdata in a_answer:
                        ips.append(a_rdata.address)
                        found += 1
                    if not found:
                        no_address.append(ns_name)
                except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                    no_address.append(ns_name)           # stable states
                except Exception:
                    lost.append(ns_name)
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


def _bounded(text, limit: int = _REASON_LIMIT) -> str:
    """Single-line, printable, length-bounded text for a stored reason.

    DNS answers are untrusted: names and addresses taken from them are cut and
    stripped of control characters wherever they are stored or shown.
    """
    cleaned = re.sub(r"[^\x20-\x7e]", "?", str(text))
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 3] + "..."


_NAMES_SHOWN = 8


def _name_list(items) -> str:
    """Comma-joined, sanitised, bounded list of addresses or names."""
    shown = [_bounded(i, 64) for i in items[:_NAMES_SHOWN]]
    text = ", ".join(shown)
    if len(items) > _NAMES_SHOWN:
        text += f" and {len(items) - _NAMES_SHOWN} more"
    return text


def _unanswered_reason(unanswered: list, unresolved: list, not_asked=(),
                       bad_keys=()) -> str:
    """Reason text of the DNSKEY not-checked entry (276 D-37, D-45): the
    addresses that gave no usable authoritative answer, the nameserver names
    whose lookup failed, which of both were never asked for want of time, and
    the servers with a DNSKEY record that could not be used. All of it comes
    from DNS and is cleaned and cut here."""
    unanswered = [i for i in unanswered if i not in not_asked]
    unresolved = [n for n in unresolved if n not in not_asked]
    parts = []
    if not_asked:
        parts.append("no time left to ask " + _name_list(list(not_asked)))
    if unanswered:
        parts.append("no usable authoritative answer from " + _name_list(unanswered))
    if unresolved:
        parts.append("the address of nameserver " + _name_list(unresolved)
                     + " could not be looked up")
    if bad_keys:
        parts.append("an unusable DNSKEY record from " + _name_list(list(bad_keys)))
    return _bounded("; ".join(parts))


def _query_rrset(domain: str, rdtype, ns_ip: str, timeout: int, ns_port: int = 53,
                 diag: dict = None):
    """Query a specific RR type from an authoritative nameserver.

    Creates a query with DO bit (want_dnssec=True) and clears RD flag so
    authoritative servers respond without recursion refusal.

    *ns_port* defaults to 53 but can be overridden for lab resolvers on
    non-standard ports (e.g. bind9-dnssec on 15353).

    Returns the DNS response message, or None on failure. *diag* (optional dict)
    is an out-parameter, in the style of ``_resolve_ns``: on failure
    ``diag["detail"]`` says why (a timeout, or the credential-safe exception).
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
    except dns.exception.Timeout:
        if diag is not None:
            diag["detail"] = "timed out"
        return None
    except Exception as exc:
        if diag is not None:
            diag["detail"] = _bounded(safe_str(exc), 120)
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


def _is_answer(response, ns_ip: str, resolver_host) -> bool:
    """True when *response* is an authoritative NOERROR or NXDOMAIN answer.

    The AA flag is waived only for the configured resolver host, which is
    resolver-trusting and never sets it (257 review R2-WR-01).
    """
    if response.rcode() not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
        return False
    queried_resolver = bool(resolver_host) and ns_ip == resolver_host
    return queried_resolver or bool(response.flags & dns.flags.AA)


def _why_not_answer(response, ns_ip: str) -> str:
    """Why *response* from *ns_ip* is not an authoritative answer."""
    rc = response.rcode()
    if rc not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
        return f"{ns_ip} answered {dns.rcode.to_text(rc)}"
    return f"{ns_ip} answered non-authoritatively (AA flag clear)"


def _detect_nsec(domain: str, signed_ips: list, ns_port: int, resolver_host,
                 share_deadline: float):
    """Detect NSEC vs NSEC3 with an NXDOMAIN probe, as a three-state result.

    Returns ``(status, nsec_type, reason)``: ``present`` (type NSEC or NSEC3),
    ``absent`` (an authoritative answer carrying neither) or ``not_checked``
    (every try timed out, errored, returned a non-answer rcode or lacked AA, or
    no time was left; never read as absent). The probe goes to the first signed
    server, then to the next signed one if that fails, at most _NSEC_TRIES; each
    try gets an equal half of the share that ends at *share_deadline*.
    """
    # strip: the root (".") must not become an empty label
    probe_domain = f"_quirk_probe_.{domain.strip('.')}"
    per_try = max(share_deadline - time.monotonic(), 0) / _NSEC_TRIES
    reasons = []
    for ns_ip in signed_ips[:_NSEC_TRIES]:
        left = share_deadline - time.monotonic()
        if left <= 0:
            reasons.append("no time left for the NSEC probe")
            break
        diag: dict = {}
        response = _query_rrset(probe_domain, dns.rdatatype.A, ns_ip,
                                min(per_try, left), ns_port=ns_port, diag=diag)
        if response is None:
            reasons.append(f"{ns_ip} did not answer the NSEC probe ({diag.get('detail', 'no reply')})")
            continue
        if not _is_answer(response, ns_ip, resolver_host):
            reasons.append(_why_not_answer(response, ns_ip))
            continue
        for rrset in response.authority:
            if rrset.rdtype == dns.rdatatype.NSEC:   # 47
                return "present", "NSEC", ""
            if rrset.rdtype == dns.rdatatype.NSEC3:  # 50
                return "present", "NSEC3", ""
        return "absent", None, ""
    return "not_checked", None, _bounded("; ".join(reasons) or "no signed nameserver to probe")


def _find_parent_zone(domain: str, resolver, walk_deadline: float):
    """Find the enclosing parent zone of *domain* and its nameserver addresses.

    Starts at the parent label and goes up while an ancestor answers NXDOMAIN or
    has no NS records (RFC 4035 delegation can skip labels); the first ancestor
    with nameserver addresses is the parent. The root is a valid parent and has
    none above it. Any other failure (SERVFAIL, REFUSED, silence, a resolver
    error, names that do not resolve, no time left) ends the walk: skipping up
    past it would let the root's NXDOMAIN read as a false "no DS" (D-05, walk
    rule 4). Every ancestor goes through ``_resolve_ns`` on the same path as the
    zone's own nameservers, and all of them together end by *walk_deadline*.

    Returns ``(parent_text, addresses, reason)``; addresses are de-duplicated and
    sorted, and empty with a reason when the parent could not be found.
    """
    ancestor = dns.name.from_text(domain).parent()
    while True:
        label = ancestor.to_text(omit_final_dot=True) or "."
        left = walk_deadline - time.monotonic()
        if left <= 0:
            return None, [], f"ran out of time looking for the nameservers of {label}"
        diag: dict = {}
        ips = _resolve_ns(ancestor.to_text(), left, resolver=resolver, diag=diag)
        if ips:
            return label, sorted(set(ips), key=_address_key), ""
        no_ns = (diag.get("kind") == OUTCOME_ANSWERED
                 and diag.get("detail") in ("nxdomain", "no-ns-answer"))
        if not no_ns:
            why = diag.get("detail") or "its nameserver names did not resolve"
            return None, [], _bounded(f"nameservers of {label} not found: {why}")
        if ancestor == dns.name.root:
            return None, [], "no enclosing zone with nameservers was found"
        ancestor = ancestor.parent()


def _query_parent_ds(domain: str, parent: str, addresses: list, ns_port: int,
                     resolver_host, deadline: float):
    """Ask the parent zone's servers in turn for the DS records of *domain*.

    Returns ``(status, ds_records, queried_ip, reason)``. An answer is an
    authoritative (or resolver-waived) NOERROR or NXDOMAIN. DS records count
    only when their owner is the scanned zone. An empty answer whose authority
    SOA owner is the zone itself came from a child-only server, and under the
    resolver waiver an empty NOERROR with NS and no SOA is a referral (D-26):
    both move on to the next server. Any other empty answer is ``absent``. When
    no server qualifies the result is ``not_checked`` with a reason; there is no
    recursive-resolver fallback (D-06).
    """
    zone = dns.name.from_text(domain)
    last = "no parent nameserver was asked"
    asked = 0
    for index, ns_ip in enumerate(addresses):
        left = deadline - time.monotonic()
        if left <= 0:
            last = "no time left"
            break
        diag: dict = {}
        response = _query_rrset(
            domain, dns.rdatatype.DS, ns_ip,
            left / min(len(addresses) - index, _DS_MAX_SPLIT),
            ns_port=ns_port, diag=diag)
        asked += 1
        if response is None:
            last = f"{ns_ip} did not answer ({diag.get('detail', 'no reply')})"
            continue
        if not _is_answer(response, ns_ip, resolver_host):
            last = _why_not_answer(response, ns_ip)
            continue
        for rrset in response.answer:
            if rrset.rdtype == dns.rdatatype.DS and rrset.name == zone:
                return "present", _parse_ds_records(rrset), ns_ip, ""
        soa_owners = [r.name for r in response.authority if r.rdtype == dns.rdatatype.SOA]
        if zone in soa_owners:
            last = f"{ns_ip} answered as the zone itself, not as its parent"
            continue
        waived = bool(resolver_host) and ns_ip == resolver_host
        if (waived and response.rcode() == dns.rcode.NOERROR and not soa_owners
                and any(r.rdtype == dns.rdatatype.NS for r in response.authority)):
            last = f"{ns_ip} answered with a referral"
            continue
        return "absent", [], ns_ip, ""
    return "not_checked", [], None, _bounded(
        f"no authoritative DS answer from the parent zone {parent} "
        f"({asked} of {len(addresses)} nameservers asked): {last}")


def _scan_domain(domain: str, timeout: int, logger, session_start=None, resolver: str = None, outcomes=None) -> list:
    """Scan a single domain for DNSSEC posture.

    *resolver* is an optional ``host:port`` string.  When set, all DNS
    queries (NS resolution + RR queries) are sent to that specific resolver
    instead of the system resolver.  Required for lab bind9 instances on
    non-standard ports (e.g. 127.0.0.1:15353).

    Returns list of CryptoEndpoint objects for this domain.

    Stages inside the one per-domain deadline (276 D-08): name resolution and
    DNSKEY queries (a fixed share), the NSEC probe (half of what is then left),
    and the DS check (everything left; finding the parent zone ends by half of
    it). DS records are read from the parent zone's authoritative servers
    (D-05, D-26), never from the child; the chain is judged per nameserver
    (D-32). A DS or NSEC query that gives no answer is recorded as
    ``not_checked`` in ``dnssec_scan_json`` and as one extra row with a
    ``scan_error`` (D-09), never as an absent record. New ``dnssec_scan_json``
    keys on every row of a signed zone: ``ds_status`` (present, absent,
    not_checked, not_applicable for the root), ``nsec_status`` (present, absent,
    not_checked), ``ds_parent_zone``, ``ds_queried``, ``ns_answered``,
    ``chain_broken_at`` and ``not_checked`` (a list of ``{"check", "reason"}``).
    ``chain_valid`` stays None unless DS records were read.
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

    def _stage_left():
        """Remaining DNSKEY-stage budget, or None when it is spent."""
        left = stage_deadline - time.monotonic()
        return left if left > 0 else None

    diag: dict = {}
    ns_ips = _resolve_ns(domain, resolve_timeout, resolver=resolver, diag=diag)
    if outcomes is not None:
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
    bad_key_ips = []         # answered, with an unusable key beside usable ones
    never_asked = []         # no stage time left when their turn came
    key_tags = {}            # address -> set of that server's own key tags (D-32)
    failure_kind = OUTCOME_UNREACHABLE
    failure_detail = ""
    for position, candidate_ip in enumerate(addresses):
        _t = _stage_left()
        if not _t:
            never_asked = addresses[position:]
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
        keys = _parse_dnskeys(dnskey_rrset)
        if not keys:
            # 276 D-33: a DNSKEY RRset with no usable key is not signed, not
            # unsigned and never outvotes a valid answer; it is an unexpected
            # response (the address is one the scanner itself asked).
            failure_kind = OUTCOME_UNEXPECTED_RESPONSE
            failure_detail = (
                f"malformed DNSKEY RRset from authoritative nameserver "
                f"{_bounded(candidate_ip, 64)}: no usable key"
            )
            if logger:
                logger.warning(
                    "DNSSEC: %s returned a DNSKEY RRset with no usable key for %s",
                    candidate_ip, domain,
                )
            continue
        if len(keys) < len(dnskey_rrset):
            bad_key_ips.append(candidate_ip)
        signed_ips.append(candidate_ip)
        key_tags[candidate_ip] = {k["tag"] for k in keys}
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

    # 276 D-37 (review CR-01): a server that gave no usable authoritative answer
    # (silent, SERVFAIL, non-authoritative, unusable keys, or never asked for want
    # of time) and a nameserver name whose lookup failed are recorded, because a
    # weak key served only by them would otherwise read as fixed. A name that is
    # NXDOMAIN or has no IPv4 address is a stable state, stored but not an error.
    heard = set(signed_ips) | set(unsigned_ips)
    unanswered = [ip for ip in addresses if ip not in heard]
    unresolved = [_bounded(n, 64) for n in diag.get("ns_lookup_failed", ())]
    no_address = [_bounded(n, 64) for n in diag.get("ns_no_address", ())]
    not_asked = ([_bounded(ip, 64) for ip in never_asked]
                 + [_bounded(n, 64) for n in diag.get("ns_no_time", ())])
    disclosure = {
        "ns_unanswered": [_bounded(ip, 64) for ip in unanswered[:50]],
        "ns_unresolved": unresolved[:50],
        "ns_no_address": no_address[:50],
        "ns_not_asked": not_asked[:50],
        "ns_bad_keys": [_bounded(ip, 64) for ip in bad_key_ips[:50]],
    }
    dnskey_gap = None
    if unanswered or unresolved or bad_key_ips:
        dnskey_gap = {"check": "DNSKEY", "reason": _unanswered_reason(
            unanswered, unresolved, not_asked, bad_key_ips)}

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
            "not_checked": [],
            **disclosure,
        }
        if dnskey_gap:
            scan_dict["not_checked"].append(dnskey_gap)
        unsigned_rows = [CryptoEndpoint(
            host=domain,
            port=resolver_port,
            protocol="DNSSEC",
            cert_pubkey_alg="NONE",
            cert_pubkey_size=None,
            dnssec_scan_json=json.dumps(scan_dict),
            service_detail="unsigned-zone",
            scanned_at=now,
        )]
        if scan_dict["not_checked"]:
            unsigned_rows.append(_not_checked_row(
                domain, resolver_port, scan_dict, scan_dict["not_checked"], now))
        return unsigned_rows

    # Signed zone — keys merged across the signed answers, sorted
    dnskeys = [merged_keys[k] for k in sorted(merged_keys)]
    not_checked = []

    # 276 D-08/D-09: the NSEC probe, a three-state result. It may use half of
    # what is left after the DNSKEY stage, so the DS stage keeps the rest.
    nsec_start = time.monotonic()
    nsec_status, nsec_type, nsec_reason = _detect_nsec(
        domain, signed_ips, resolver_port, resolver_host,
        nsec_start + max(deadline - nsec_start, 0) * _NSEC_STAGE_SHARE,
    )
    if nsec_status == "not_checked":
        not_checked.append({"check": "NSEC", "reason": nsec_reason})

    # 276 D-05/D-06/D-26: DS records live in the parent zone, so find that zone
    # (the walk ends by its share of the DS stage) and ask its servers; a DS held
    # at the child, in its DNSKEY answer or at its apex, is never used.
    ds_start = time.monotonic()
    ds_status = "not_checked"
    ds_records = []
    ds_parent_zone = None
    ds_queried = None
    if dns.name.from_text(domain) == dns.name.root:
        ds_status = "not_applicable"   # the root has no parent zone
    else:
        parent, parent_ips, ds_reason = _find_parent_zone(
            domain, resolver, ds_start + max(deadline - ds_start, 0) * _DS_WALK_SHARE)
        ds_parent_zone = parent
        if parent_ips:
            ds_status, ds_records, ds_queried, ds_reason = _query_parent_ds(
                domain, parent, parent_ips, resolver_port, resolver_host, deadline)
        if ds_status == "not_checked":
            not_checked.append({"check": "DS", "reason": ds_reason})

    if dnskey_gap:
        not_checked.append(dnskey_gap)

    # Stable order, whichever stage ran first: DS, then NSEC, then DNSKEY.
    not_checked.sort(key=lambda n: n["check"] != "DS")

    # 276 D-32: the chain is judged per nameserver, never on the merged keys: a
    # validating resolver sees one server's keys. A signed server whose own keys
    # match no DS, and every server that answered unsigned beside a signed one,
    # break the chain. Only a DS actually read can say so.
    chain_valid = None
    chain_broken_at = []
    if ds_records:
        ds_tags = {ds["key_tag"] for ds in ds_records}
        failing = [ip for ip in signed_ips if not (key_tags[ip] & ds_tags)]
        failing += unsigned_ips
        chain_broken_at = sorted(set(failing), key=_address_key)
        chain_valid = not chain_broken_at
    ns_answered = sorted(set(signed_ips) | set(unsigned_ips), key=_address_key)

    scan_dict = {
        "domain": domain,
        "ns_queried": ns_ip,
        "signed": True,
        "dnskeys": dnskeys,
        "ds_records": ds_records,
        "nsec_type": nsec_type,
        "chain_valid": chain_valid,
        "ns_disagreement": ns_disagreement,
        "ns_answered": ns_answered,
        "chain_broken_at": chain_broken_at,
        "ds_status": ds_status,
        "nsec_status": nsec_status,
        "ds_parent_zone": ds_parent_zone,
        "ds_queried": ds_queried,
        "not_checked": not_checked,
        **disclosure,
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

    # 276 D-09: a DS or NSEC check that gave no result is one extra row at the
    # zone's host and port. Its scan_error makes closure refuse there; with no
    # algorithm it adds nothing to the CBOM, and it renders as INFO "DNSSEC
    # checks not completed" (D-10). The target outcome stays the one ANSWERED.
    if not_checked:
        endpoints.append(_not_checked_row(
            domain, resolver_port, scan_dict, not_checked, now))

    return endpoints


def _not_checked_row(domain, port, scan_dict, not_checked, now):
    """The one extra row of a zone whose DNSSEC checks did not all complete."""
    return CryptoEndpoint(
        host=domain,
        port=port,
        protocol="DNSSEC",
        cert_pubkey_alg=None,
        cert_pubkey_size=None,
        service_detail="dnssec-not-checked",
        dnssec_scan_json=json.dumps(scan_dict),
        scan_error=_bounded("DNSSEC checks not completed: " + "; ".join(
            f"{n['check']}: {n['reason']}" for n in not_checked), 500),
        scan_error_category="exception",
        scanned_at=now,
    )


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
    additional entries for unsigned zones, NSEC exposure, DS chain breaks and,
    when a DS or NSEC check gave no result, one ``dnssec-not-checked`` row.

    With a *resolver* set, the resolver also finds the nameservers of each
    zone's parent zone, and those nameservers receive one DS query per signed
    zone, on the resolver's port.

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
