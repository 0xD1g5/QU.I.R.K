"""Zone-aware, multi-address DNS fake for the DNSSEC scanner (Phase 276, D-07..D-09).

A helper module, not a test file. ``DnsWorld`` stands in for both DNS paths the
scanner uses: ``dns.resolver.resolve`` (direct path, no configured resolver)
and ``dns.query.udp_with_fallback`` (the configured resolver and every query to
a zone's own nameservers). Plan 07 reuses it for the DS and NSEC stages.

Interface
---------
``DnsWorld(zones, replies=None, *, dead_names=(), clock=None, nonzone="noanswer")``

* ``zones``: ``{zone: [ns address, ...]}``. The i-th address is served by the
  nameserver name ``ns<i>.<zone>``; list one address twice for two names on one
  address. The list order is the order the NS answer is returned in, so a test
  permutes it to prove order independence.
* ``replies``: ``{(address, "DNSKEY"|"DS"|"A"|...): spec}``, ``spec`` being
    - ``"empty"`` (the default for any unlisted query): NOERROR, AA, no answer
    - ``"timeout"``: a silent server (raises ``dns.exception.Timeout``)
    - ``"signed"``: NOERROR, AA, one DNSKEY (``DNSKEY_A``)
    - ``"lame"``: NOERROR, AA clear, no answer; ``"servfail"``: SERVFAIL
    - a list of rdata strings: NOERROR, AA, that answer for the query type
    - a dict with optional ``rcode`` (int), ``aa`` (default True), ``answer``
      (list of rdata strings), ``owner`` (owner name of that answer, default the
      query name), ``extra`` (``[(type, [rdata strings])]`` added to the answer
      section beside it, as a DS riding in a DNSKEY answer), ``authority_soa``
      and ``authority_ns`` (owner names) and ``authority_nsec`` (``"NSEC"`` or
      ``"NSEC3"``)
  DNSKEY replies are keyed per address, so servers can disagree.
* ``dead_names``: nameserver names whose A lookup is silent.
* ``ns_failures`` (plan 07): ``{name: "servfail" | "refused" | "timeout"}``, how
  the NS lookup of that one name fails (direct path: ``NoNameservers`` or a
  silent lookup; resolver path: that rcode, or silence).
* ``bogus`` (D-34): zones a validating resolver refuses: an NS or A lookup at or
  below one is SERVFAIL unless the query has checking disabled.
* ``clock``: a ``FakeClock``; a silent reply or a dead-name lookup advances it
  by the timeout it was given, exactly as a real silent server would.
* ``nonzone``: what a lookup of the NS records of a name that is not a zone
  apex does: ``"noanswer"`` (NoAnswer), ``"nxdomain"`` or ``"nonameservers"``.

``world.calls`` records ``(address, qname, type, timeout)`` for every
query (an address of ``"direct"`` is the system resolver path). ``world.scan``
runs ``scan_dnssec_targets`` inside the patches.
"""
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import base64

import dns.exception
import dns.flags
import dns.message
import dns.name
import dns.rcode
import dns.rdatatype
import dns.resolver
import dns.rrset

KEY_A = base64.b64encode(bytes(range(64))).decode()
KEY_B = base64.b64encode(bytes(range(1, 65))).decode()
DNSKEY_A = f"257 3 13 {KEY_A}"
DNSKEY_B = f"256 3 13 {KEY_B}"

RESOLVER_IP = "192.0.2.53"


class FakeClock:
    """Stands in for the scanner module's ``time``: ``monotonic()`` only moves
    when a silent server or a dead name uses up the timeout it was given."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class DnsWorld:
    def __init__(self, zones, replies=None, *, dead_names=(), clock=None,
                 nonzone="noanswer", ns_failures=None, bogus=()):
        self.zones = {dns.name.from_text(z): list(ips) for z, ips in zones.items()}
        self.replies = dict(replies or {})
        self.dead = {dns.name.from_text(n) for n in dead_names}
        self.clock = clock
        self.nonzone = nonzone
        self.ns_failures = {dns.name.from_text(n): how
                            for n, how in (ns_failures or {}).items()}
        self.bogus = {dns.name.from_text(z) for z in bogus}
        self.calls = []
        self.addr = {}
        for zone, ips in self.zones.items():
            for i, ip in enumerate(ips):
                self.addr[dns.name.from_text(f"ns{i}", zone)] = ip

    # -- helpers ----------------------------------------------------------
    def _silent(self, timeout):
        if self.clock is not None and timeout:
            self.clock.now += timeout
        raise dns.exception.Timeout()

    def _ns_names(self, zone):
        return [dns.name.from_text(f"ns{i}", zone) for i in range(len(self.zones[zone]))]

    def _lookup_a(self, name, timeout):
        if name in self.dead:
            self._silent(timeout)
        return self.addr.get(name)

    def dnskey_calls(self, address=None):
        return [c for c in self.calls
                if c[2] == "DNSKEY" and (address is None or c[0] == address)]

    def _is_bogus(self, name):
        return any(name.is_subdomain(z) for z in self.bogus)

    # -- direct path: dns.resolver.resolve --------------------------------
    def resolve_unchecked(self, _resolver, qname, rdtype, lifetime):
        return self.resolve(qname, rdtype, lifetime, checking_disabled=True)

    def resolve(self, qname, rdtype, lifetime=None, checking_disabled=False, **kw):
        name = dns.name.from_text(str(qname))
        if self._is_bogus(name) and not checking_disabled:
            raise dns.resolver.NoNameservers()
        rdtype = rdtype if isinstance(rdtype, str) else dns.rdatatype.to_text(rdtype)
        self.calls.append(("direct", name.to_text(omit_final_dot=True), rdtype, lifetime))
        if rdtype == "NS":
            how = self.ns_failures.get(name)
            if how == "timeout":
                self._silent(lifetime)
            if how:
                raise dns.resolver.NoNameservers()
            if name not in self.zones:
                if self.nonzone == "nxdomain":
                    raise dns.resolver.NXDOMAIN()
                if self.nonzone == "nonameservers":
                    raise dns.resolver.NoNameservers()
                raise dns.resolver.NoAnswer()
            return [SimpleNamespace(target=n) for n in self._ns_names(name)]
        ip = self._lookup_a(name, lifetime)
        if ip is None:
            raise dns.resolver.NoAnswer()
        return [SimpleNamespace(address=ip)]

    # -- udp_with_fallback ------------------------------------------------
    def _spec_response(self, request, spec):
        q = request.question[0]
        t = dns.rdatatype.to_text(q.rdtype)
        if spec == "timeout":
            self._silent(self._timeout)
        if spec == "signed":
            spec = [DNSKEY_A]
        if spec == "lame":
            spec = {"aa": False}
        if spec == "servfail":
            spec = {"rcode": dns.rcode.SERVFAIL, "aa": False}
        if spec == "empty":
            spec = {}
        if isinstance(spec, list):
            spec = {"answer": spec}
        r = dns.message.make_response(request)
        if spec.get("aa", True):
            r.flags |= dns.flags.AA
        if "rcode" in spec:
            r.set_rcode(spec["rcode"])
        if spec.get("answer"):
            r.answer.append(dns.rrset.from_text(
                dns.name.from_text(spec["owner"]) if "owner" in spec else q.name, 300, "IN", t, *spec["answer"]))
        for extra_type, extra_rdata in spec.get("extra", ()):
            r.answer.append(dns.rrset.from_text(
                q.name, 300, "IN", extra_type, *extra_rdata))
        if spec.get("authority_nsec") == "NSEC":
            r.authority.append(dns.rrset.from_text(
                q.name, 300, "IN", "NSEC", "next.example. A RRSIG NSEC"))
        elif spec.get("authority_nsec") == "NSEC3":
            r.authority.append(dns.rrset.from_text(
                q.name, 300, "IN", "NSEC3", "1 0 0 - " + "0" * 32 + " A"))
        if spec.get("authority_soa"):
            r.authority.append(dns.rrset.from_text(
                dns.name.from_text(spec["authority_soa"]), 300, "IN", "SOA",
                "ns0.example. hostmaster.example. 1 3600 600 86400 300"))
        if spec.get("authority_ns"):
            r.authority.append(dns.rrset.from_text(
                dns.name.from_text(spec["authority_ns"]), 300, "IN", "NS", "ns0.example."))
        return r

    def udp(self, request, where, port=53, timeout=None, **kw):
        q = request.question[0]
        name = q.name
        t = dns.rdatatype.to_text(q.rdtype)
        self.calls.append((where, name.to_text(omit_final_dot=True), t, timeout))
        self._timeout = timeout
        if (where == RESOLVER_IP and t in ("NS", "A") and self._is_bogus(name)
                and not request.flags & dns.flags.CD):
            r = dns.message.make_response(request)
            r.set_rcode(dns.rcode.SERVFAIL)
            return r, False
        if where == RESOLVER_IP and t == "NS":
            how = self.ns_failures.get(name)
            if how == "timeout":
                self._silent(timeout)
            r = dns.message.make_response(request)
            if how:
                r.set_rcode(dns.rcode.SERVFAIL if how == "servfail" else dns.rcode.REFUSED)
                return r, False
            if name in self.zones:
                r.answer.append(dns.rrset.from_text(
                    name, 300, "IN", "NS", *[n.to_text() for n in self._ns_names(name)]))
            elif self.nonzone == "nxdomain":
                r.set_rcode(dns.rcode.NXDOMAIN)
            return r, False
        if where == RESOLVER_IP and t == "A" and name in self.addr:
            ip = self._lookup_a(name, timeout)
            r = dns.message.make_response(request)
            r.answer.append(dns.rrset.from_text(name, 300, "IN", "A", ip))
            return r, False
        spec = self.replies.get((where, t), "empty")
        return self._spec_response(request, spec), False

    # -- run --------------------------------------------------------------
    def scan(self, targets, timeout=5, *, resolver=None, outcomes=None, logger=None):
        from quirk.scanner.dnssec_scanner import scan_dnssec_targets
        with ExitStack() as stack:
            # One system resolver, whatever this machine is configured with: a
            # failed lookup is asked at every one, which moves call counts.
            stack.enter_context(patch.object(
                dns.resolver.Resolver, "read_resolv_conf",
                lambda self, f=None: setattr(self, "nameservers", ["127.0.0.1"])))
            stack.enter_context(patch(
                "quirk.scanner.dnssec_scanner.dns.resolver.Resolver.resolve", side_effect=self.resolve))
            # create: absent on the pre-276 tree the red runs use
            stack.enter_context(patch(
                "quirk.scanner.dnssec_scanner._resolve_unchecked",
                side_effect=self.resolve_unchecked, create=True))
            stack.enter_context(patch(
                "quirk.scanner.dnssec_scanner.dns.query.udp_with_fallback",
                side_effect=self.udp))
            stack.enter_context(patch("quirk.scanner.dnssec_scanner.DNSPYTHON_AVAILABLE", True))
            if self.clock is not None:
                stack.enter_context(patch("quirk.scanner.dnssec_scanner.time", self.clock))
            return scan_dnssec_targets(
                list(targets), timeout=timeout, outcomes=outcomes, logger=logger,
                resolver=f"{resolver}:53" if resolver else None)


def serialize(rows):
    """The row fields a verdict is judged on, in a comparable form."""
    return [(r.host, r.port, r.cert_pubkey_alg, r.cert_pubkey_size,
             r.service_detail, r.dnssec_scan_json) for r in rows]
