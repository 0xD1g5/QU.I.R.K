"""Phase 180 Plan 04 (CLOSE-01): the two-sided, machine-observed closure computation.

This module is the requirement's substance. Plan 01 made scope-signature comparability
sound (adding the target-set digest that closes the estate-blind hole); this module is
what USES that soundness to decide closure. The failure being prevented is a client
attestation claiming remediation that never happened, so every design tension here
resolves toward under-claiming: refuse over proceed, ``not_observed`` over ``closed``,
machine-observed over asserted.

THE TWO-SIDED CONDITION (CLOSE-01): a fingerprint closes if and only if BOTH sides
hold — (a) it was present in a scope-comparable PRIOR scan, AND (b) the CURRENT scan
positively rechecked that fingerprint's host:port with a HEALTHY probe and did not find
it there. Absence alone is NEVER sufficient. This copies Qualys's explicit guardrail —
"does not mark a QID closed if the scanner did not recheck it" — which Tenable and Orca
concur with. A vanished host, a curtailed scan, or a shrunk target list is not evidence
of remediation.

``no_targets`` and ``not_run`` probe statuses (and ``unhealthy``) all yield
``not_observed``, never ``closed`` — the recheck never actually happened, or happened
and produced no positive signal either way.

A MISSING scope signature on either side of the comparison is NOT-COMPARABLE, never
comparable-by-default — this honours ``persist_scope_signature``'s docstring
(``quirk/intelligence/scope_signature.py``), written specifically for this module to
respect: a scan that crashed before producing a signature leaves no row at all, which is
the honest outcome, not a clean baseline to compare against.

Phase 229 (FIND-11) refinements: clauses (c)/(d) work on protocol SETS per host:port. A
host:port whose current rows are all non-live (CLOSED/ADVISORY protocol, scan_error
set, or a protocol no probe family classifies, e.g. UNKNOWN after a probe timeout) is
refused (``refused_probe``), and so is one carrying ANY unclassified asset row beside a
classified one (229-REVIEW iteration-2 CR-01). Clause (d) takes the families of the PRIOR scan's
protocols at that host:port (fallback: the live current protocols) and requires, PER HOST:PORT
(229-VERIFICATION gap 1, plan 229-12), that EACH family have a LIVE row at that same host:port
in the current scan and be rechecked through ``probe_family_rechecked``; a family healthy
elsewhere in the scan is not enough, and any CLOSED row or scan_error row at the host:port
refuses it. A plaintext-HTTP family closes only on a live HTTP row or on a live
fingerprint-stage re-identification (``_FINGERPRINT_RECLASS_PROTOCOLS``: TLS/SSH) whose
family was not live at that host:port in the DETECTING scan (``_host_port_rechecked``); a
co-resident SAML/JWT row is not reclassification. Any protocol with no probe family refuses. A closure is also written on the CURRENT scan
(closed fingerprint row, plus a closed item when none exists) so every current-scan
reader sees it (D-03). A REFUSED candidate is carried onto the current scan as a
``not_observed`` fingerprint row, so the next scan can still close it and burndown
keeps counting it; for such a row, clause (d) takes its families from the scan that
last DETECTED it (229-REVIEW WR-03). When such a row closes, the detecting row (and,
once all its constituents are closed, that scan's item) flips to ``closed`` too, and
the current scan gets a closed item when it has none, exactly as on the direct path
(229-REVIEW iteration-2 WR-03). The whole computation refuses
(``refused_missing_snapshot``) when the current scan has no remediation rows at all
(229-REVIEW CR-02).

Prior-scan selection deliberately does NOT use
``quirk/dashboard/api/routes/trends.py::_list_session_timestamps`` (nor its Phase 229
successor ``quirk.intelligence.trends.list_session_timestamps``). That helper folds
NULL-``scan_run_id`` (sensor-origin) rows into session grouping via a millisecond-
timestamp fallback key — precisely the sensor-origin population Phase 179 excluded from
scope-signature coverage (179-CONTEXT.md Sensor-Origin Coverage). Reusing it here would
silently re-admit sensor rows into a closure computation that must stay scoped to
``scan_run_id``-bearing CLI scans. Instead, the prior scan is selected purely by
``ScanScopeSignature.created_at DESC`` (T-180-22).

Probe health is READ from ``probe_health_json`` and NEVER re-derived from
``scan_error``/exit status — see TRIAGE-176-03: an SSH scan invocation bug caused every
scan to exit 0 with ``scan_error`` NULL while the probe had, in fact, silently degraded
to a banner grab. Trusting exit status here would let a probe reported healthy after
silent degradation close items that were never really rechecked (T-180-19). A malformed
or empty ``probe_health_json`` blob is treated as an empty dict, which makes every family
resolve to ``not_run`` and therefore every candidate closure resolve to ``not_observed``
— the honest failure direction (T-180-24).

D-28 — there is NO human-assert path, and its absence is enforced mechanically, not just
by convention. ``compute_closure``'s only positional inputs are ``db_path`` and
``scan_run_id``; the keyword-only ``aliases`` is operator host-identity config (Phase 249
D-05), not state — no flag, config key, environment variable, or function parameter
anywhere lets a caller supply a state (T-180-21). See ``tests/test_closure_verification.py``'s
``# CLOSE-01 (D-28)`` section for the falsifiable source-level proof, including a
negative control.

This module must NEVER reach the quantum-readiness weighting module
(ADVISORY-01, standing across Phases 177-181), nor the dashboard layer.
``tests/test_remediation_advisory_guard.py`` enforces the former with an
AST-level guard.

CLOSE-02 (Plan 05, D-29..D-32) — ``resurfaced``/``reclosed``: a fingerprint whose most
recent PERSISTED row says ``closed`` and that is detected again in the CURRENT scan
becomes ``resurfaced``, never a brand-new finding and never silently folded back into
``open``. D-29 rejects reading ``RemediationClosureEvent`` as an input to this decision —
the event table is a RECORD of what happened, never a second source of truth an in-place
row read has to agree with; the transition reads the persisted fingerprint row only. A
``resurfaced`` fingerprint can close again through the identical two-sided condition that
governs a first closure; the resulting STATE is ``closed`` (D-30 — there is no fifth
``ITEM_STATES`` member for "closed after a regression"), but the EVENT written is
``reclosed``, so the retained event sequence (``closed`` -> ``resurfaced`` -> ``reclosed``,
each row APPENDED and never rewritten — see ``tests/test_closure_events.py``'s append-only
guard) is what keeps the regression legible to a downstream reader. D-31: the resurface
path consumes the SAME ``scans_are_comparable`` verdict already computed for the whole
``compute_closure`` call — a scope mismatch or missing signature refuses resurfacing in
BOTH directions, exactly like it refuses closing; there is deliberately no second gate.
``closure_counts`` (D-32) is the single function that reports ``resurfaced`` separately
AND folds it into ``open_like`` (reading ``OPEN_LIKE_STATES``, never an inline literal),
so the two facts cannot drift apart across callers.

Pipeline wiring into ``run_scan.py`` is Plan 06's responsibility, NOT this module's —
nothing here is called from the scan pipeline yet.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional, Tuple

from sqlalchemy import func

from quirk.db import get_session
from quirk.intelligence.closure_disclosure import record_closure_state
from quirk.intelligence.remediation import (
    CLOSURE_EVENT_TYPES,
    DEFAULT_ITEM_STATE,
    ITEM_STATES,
    OPEN_LIKE_STATES,
    RESURFACED_STATE,
)
from quirk.intelligence.evidence import NON_ASSET_PROTOCOLS
from quirk.ticketing.base import TicketingChannel
from quirk.util.identity_aliases import alias_host, validate_alias_map
from quirk.util.tls_rows import is_observed_mtls
from quirk.intelligence.scope_signature import (
    EMAIL_TLS_FAMILY_LABELS,
    SCOPE_SIGNATURE_VERSION,
    tls_suite_check_allows_closure,
    endpoint_has_family_evidence,
    family_for_protocol,
    kerberos_etype_realm,
    probe_family_rechecked,
)
from quirk.models import (
    CryptoEndpoint,
    RemediationClosureEvent,
    RemediationItem,
    RemediationItemFingerprint,
    ScanScopeSignature,
)

logger = logging.getLogger(__name__)

CLOSURE_MODEL_VERSION = "1.0.0"

# D-25: a fixed comparability ladder — the FIRST failing check names the reason. Fixed
# order means the counter a human reads is deterministic, and the most structural
# failure is reported rather than the most superficial one.
COMPARABILITY_REASONS: Tuple[str, ...] = (
    "comparable",
    "no_prior_scan",
    "missing_signature",
    "signature_version_gap",
    "missing_target_set_digest",
    "scope_mismatch",
)

_CLOSED_STATE = "closed"
# WR-03: a refused candidate is carried onto the current scan in the documented
# undetected state, never a new literal.
_NOT_OBSERVED_STATE = DEFAULT_ITEM_STATE
_TWO_SIDED_REASON = "two_sided_verified"
# 229-VERIFICATION gap 1: protocols the fingerprint stage emits for an open port, other
# than HTTP (the finding's own family) and UNKNOWN (unclassified). A live row of one of
# these is the evidence that the port was re-identified (the HTTP -> TLS move).
# tests/test_closure_verification.py pins this set against quirk/scanner/fingerprint.py
# at run time, so it cannot drift silently.
_FINGERPRINT_RECLASS_PROTOCOLS = frozenset({"SSH", "TLS"})
_RESURFACE_REASON = "detected_after_closure"

_COUNTER_KEYS: Tuple[str, ...] = (
    "closed",
    "resurfaced",
    "reclosed",
    "items_closed",
    "refused_no_prior",
    "refused_missing_signature",
    "refused_signature_version_gap",
    "refused_missing_target_set_digest",
    "refused_scope_mismatch",
    "refused_probe",
    "refused_absent_endpoint",
    "refused_missing_snapshot",
    "unchanged",
)


def _zero_counters() -> Dict[str, int]:
    return {key: 0 for key in _COUNTER_KEYS}


def select_prior_scan_run_id(session: Any, *, current_scan_run_id: str) -> Optional[str]:
    """Return the scan_run_id of the most recent OTHER scan, or None if there isn't one.

    Ordered by ``ScanScopeSignature.created_at DESC`` — deliberately NOT through
    ``trends.py::_list_session_timestamps`` (see module docstring). ``ScanScopeSignature``
    rows only ever exist for ``scan_run_id``-bearing CLI scans, which is precisely the
    population closure is scoped to.
    """
    row = (
        session.query(ScanScopeSignature)
        .filter(ScanScopeSignature.scan_run_id != current_scan_run_id)
        .order_by(ScanScopeSignature.created_at.desc())
        .first()
    )
    return row.scan_run_id if row is not None else None


def scans_are_comparable(
    session: Any, *, current_scan_run_id: str, prior_scan_run_id: Optional[str]
) -> Tuple[bool, str]:
    """Evaluate D-25's fixed comparability ladder; return (True, "comparable") or
    (False, reason) at the FIRST failing check.
    """
    if not prior_scan_run_id:
        return False, "no_prior_scan"

    current_sig = (
        session.query(ScanScopeSignature)
        .filter(ScanScopeSignature.scan_run_id == current_scan_run_id)
        .one_or_none()
    )
    prior_sig = (
        session.query(ScanScopeSignature)
        .filter(ScanScopeSignature.scan_run_id == prior_scan_run_id)
        .one_or_none()
    )
    # A MISSING signature on EITHER side is NOT-COMPARABLE, never
    # comparable-by-default (persist_scope_signature's docstring contract).
    if current_sig is None or prior_sig is None:
        return False, "missing_signature"

    if (
        current_sig.signature_version != SCOPE_SIGNATURE_VERSION
        or prior_sig.signature_version != SCOPE_SIGNATURE_VERSION
    ):
        return False, "signature_version_gap"

    if not current_sig.target_set_digest or not prior_sig.target_set_digest:
        return False, "missing_target_set_digest"

    if current_sig.digest != prior_sig.digest:
        return False, "scope_mismatch"

    return True, "comparable"


def _load_probe_health(current_sig: Optional[ScanScopeSignature]) -> Dict[str, Any]:
    if current_sig is None or not current_sig.probe_health_json:
        return {}
    try:
        loaded = json.loads(current_sig.probe_health_json)
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _write_closure_event(
    session: Any,
    *,
    slug: str,
    finding_fingerprint: Optional[str],
    scan_run_id: str,
    prior_scan_run_id: Optional[str],
    event_type: str,
    from_state: Optional[str],
    to_state: Optional[str],
    reason: Optional[str],
) -> None:
    # D-22: the write-site allowlist is enforced here, not decoratively —
    # an unvalidated allowlist is decoration.
    if event_type not in CLOSURE_EVENT_TYPES:
        raise ValueError(
            f"closure.py: refusing to write RemediationClosureEvent with "
            f"event_type={event_type!r} — not a member of CLOSURE_EVENT_TYPES"
        )
    session.add(
        RemediationClosureEvent(
            slug=slug,
            finding_fingerprint=finding_fingerprint,
            scan_run_id=scan_run_id,
            prior_scan_run_id=prior_scan_run_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            observed_at=datetime.now(timezone.utc),
        )
    )


def _detection_row(
    session: Any, row: RemediationItemFingerprint, current_scan_run_id: str
) -> Optional[RemediationItemFingerprint]:
    """The latest OPEN_LIKE row for ``row``'s fingerprint on an earlier scan.

    For a carried-forward ``not_observed`` row this is the row of the scan that
    last DETECTED the finding (229-REVIEW WR-03). Legacy pre-release
    ``not_observed`` rows (D-04) find none, because OPEN_LIKE excludes them.
    """
    return (
        session.query(RemediationItemFingerprint)
        .filter(
            RemediationItemFingerprint.slug == row.slug,
            RemediationItemFingerprint.finding_fingerprint == row.finding_fingerprint,
            RemediationItemFingerprint.state.in_(OPEN_LIKE_STATES),
            RemediationItemFingerprint.scan_run_id != current_scan_run_id,
        )
        .order_by(
            RemediationItemFingerprint.observed_at.desc(),
            RemediationItemFingerprint.id.desc(),
        )
        .first()
    )


def _detection_protocols(
    session: Any,
    detected: Optional[RemediationItemFingerprint],
    row: RemediationItemFingerprint,
    *,
    skip_expected_not_tls: bool = False,
) -> set:
    """Protocols at ``row``'s host:port in the scan of ``detected``.

    Used only for a carried-forward ``not_observed`` row (229-REVIEW WR-03) whose
    adjacent prior scan has no asset row at that host:port. Returns an empty set
    when no detecting scan or endpoint row is found (callers then fall back).
    """
    if detected is None:
        return set()
    return {
        ep.protocol
        for ep in session.query(CryptoEndpoint)
        .filter(
            CryptoEndpoint.scan_run_id == detected.scan_run_id,
            CryptoEndpoint.host == row.host,
            CryptoEndpoint.port == row.port,
        )
        .all()
        if not _is_document_row(ep.protocol)  # 278 D-27
        and not (skip_expected_not_tls and _is_expected_not_tls_row(ep))  # 278-09b D-60
    }


def _live_families_at(session: Any, scan_run_id: str, host: Any, port: Any) -> set:
    """Families LIVE at host:port in ``scan_run_id`` (same definition of live as the
    current-scan loop: a real asset, no scan_error, a protocol some probe classifies)."""
    fams = set()
    for ep in (
        session.query(CryptoEndpoint)
        .filter(
            CryptoEndpoint.scan_run_id == scan_run_id,
            CryptoEndpoint.host == host,
            CryptoEndpoint.port == port,
        )
        .all()
    ):
        if (
            ep.protocol
            and ep.protocol not in NON_ASSET_PROTOCOLS
            and ep.scan_error is None
        ):
            fam = family_for_protocol(ep.protocol)
            if fam is not None:
                fams.add(fam)
    return fams


# The one finding title that speaks about a realm's etypes (findings_evaluator).
_KERBEROS_ETYPE_TITLE = "Kerberos weak etype: "

# Phase 278 D-26/D-27: an OPENAPI row is a statement in a document, not an observation of a
# port. Nothing stored says which spec was read, so a later scan can never prove the fact is
# gone: the two OpenAPI findings are never closed automatically (a person closes them). The
# titles are spelled out here, not imported, because findings_evaluator does not import this
# module and tests/test_openapi_closure_278.py compares both spellings.
_OPENAPI_PLAINTEXT_TITLE = "API spec declares a plaintext HTTP server"
_OPENAPI_UNAUTH_TITLE = "API operations without authentication"
OPENAPI_NEVER_CLOSES_TITLES = frozenset({_OPENAPI_PLAINTEXT_TITLE, _OPENAPI_UNAUTH_TITLE})
_OPENAPI_PROTOCOL = "OPENAPI"


def _is_document_row(protocol: Any) -> bool:
    """True for a row that only reports what a spec says (never an observation of the port).

    The one predicate every per-host:port set in this module goes through, so a site cannot be
    missed (D-27). ``NON_ASSET_PROTOCOLS`` is shared with the evidence counters and stays as it
    is: adding OPENAPI there would change scores.
    """
    return protocol == _OPENAPI_PROTOCOL


# 277 review D-36: the broker finding a handshake-level row cannot show fixed. Equal to the
# title findings_evaluator emits (pinned by the Phase 277 review suite-check tests).
_BROKER_WEAK_CIPHER_TITLE = "Weak cipher suite on broker TLS endpoint"
# 278 D-19/D-39: both email suite titles close only on a clean verdict for that port. The MEDIUM needs
# the rule too: a suite it used to name (NULL, anonymous) raises the HIGH now, so the MEDIUM is no longer
# detected though nothing was fixed. ``clean`` says no weak suite is accepted, not that every suite is
# forward secret: the MEDIUM then closes with the rest of the port's suite check (D-39 adds no further rule).
_EMAIL_SUITE_TITLES = frozenset({
    "Weak cipher suite on email TLS endpoint",
    "Non-PFS cipher suite on email TLS endpoint",
})
# 278-09b D-60: the two email titles about STARTTLS itself (evaluator: "does not offer", downgrade risk).
_EMAIL_STARTTLS_TITLES = frozenset({
    "Mail service does not offer STARTTLS",
    "STARTTLS downgrade risk on SMTP",
})
_EMAIL_FINDING_TITLES = _EMAIL_SUITE_TITLES | _EMAIL_STARTTLS_TITLES
# The labels of a port that speaks plaintext first (the family's implicit-TLS labels are not in it).
_EMAIL_STARTTLS_LABELS = frozenset(
    p for p in EMAIL_TLS_FAMILY_LABELS if p.endswith("-STARTTLS")
)


def _is_expected_not_tls_row(ep: Any) -> bool:
    """278-09b D-60: the TLS scanner's answer for a plaintext-first port, exactly.

    ``fingerprint.py`` stores protocol UNKNOWN with service_detail OPEN_NOT_TLS only when the first
    handshake got a non-TLS answer (a greeting, an error line, an EOF); a timeout is TLS/TIMEOUT and a
    refused or unreachable port is CLOSED. Anything else about the row (a scan_error, a blocker, another
    detail, a NULL protocol) is a doubt and keeps its old meaning.
    """
    return (
        ep.protocol == "UNKNOWN"
        and ep.service_detail == "OPEN_NOT_TLS"
        and ep.scan_error is None
        and not ep.tls_blocker_reason
    )


def _email_row_is_conclusive_recheck(title: str, rows: Any) -> bool:
    """278-09b D-60: may the TLS scanner's OPEN_NOT_TLS row beside these email rows be ignored for ``title``?

    Only when every email row at the host:port is a STARTTLS label that completed a handshake in this
    scan (a version, no scan_error, no blocker, no sslyze fallback). A NOT_ASSESSED row, a row without a
    version, a fallback row, a refused port and an implicit-TLS label all keep the row's old meaning. The
    suite titles additionally still need the ``clean`` verdict (checked after clause (d), unchanged), and
    the STARTTLS titles need the handshake itself, not only the host's evidence carrier row.
    """
    if title not in _EMAIL_FINDING_TITLES:
        return False
    rows = list(rows)
    if not rows:
        return False
    for ep in rows:
        if ep.protocol not in _EMAIL_STARTTLS_LABELS:
            return False
        if (
            not ep.tls_version
            or ep.scan_error
            or ep.tls_blocker_reason
            or ep.sslyze_fallback
        ):
            return False
    return True


def _kerberos_realms_at(
    session: Any, scan_run_id: str, host: Any, port: Any, aliases: Mapping[str, str]
) -> set:
    """Realms whose etypes the Kerberos rows of ``host`` (its current name) at ``port``
    list in ``scan_run_id``, under whichever name that scan stored it."""
    realms = {
        kerberos_etype_realm(ep.kerberos_scan_json)
        for ep in session.query(CryptoEndpoint)
        .filter(
            CryptoEndpoint.scan_run_id == scan_run_id,
            CryptoEndpoint.port == port,
            CryptoEndpoint.protocol == "KERBEROS",
        )
        .all()
        if alias_host(ep.host, aliases) == host
    }
    return realms - {None}


def _kerberos_realms_pending(
    session: Any,
    row: RemediationItemFingerprint,
    current_scan_run_id: str,
    host: Any,
    aliases: Mapping[str, str],
) -> set:
    """Realms this finding was seen in and that no later scan has read without it.

    276 D-47/D-48. One KDC can answer for more than one realm, and the finding (host,
    port, title) does not say which, so its own history does. Replayed scan by
    scan: one that detected it adds the realms read there, one that did not (a carried or
    closed row) drops the realms read there. A scan
    that stored no realm changes nothing. Rows are matched by the host's current name,
    not by fingerprint: a renamed host's older rows have another fingerprint (D-49).
    A scan that closed the finding needs no rule of its own: it read every realm still
    pending under the name it closed, and says nothing about another name's realms.
    The current scan is left to the caller.
    """
    history: Dict[str, set] = {}
    for past in (
        session.query(RemediationItemFingerprint)
        .filter(
            RemediationItemFingerprint.slug == row.slug,
            RemediationItemFingerprint.finding_title == row.finding_title,
            RemediationItemFingerprint.port == row.port,
            RemediationItemFingerprint.scan_run_id != current_scan_run_id,
        )
        .order_by(
            RemediationItemFingerprint.observed_at.asc(),
            RemediationItemFingerprint.id.asc(),
        )
        .all()
    ):
        if alias_host(past.host, aliases) == host:
            history.setdefault(past.scan_run_id, set()).add(past.state)
    pending: set = set()
    for past_scan, states in history.items():
        read = _kerberos_realms_at(session, past_scan, host, row.port, aliases)
        if states.intersection(OPEN_LIKE_STATES):
            pending |= read
        else:
            pending -= read
    return pending


def _host_port_rechecked(
    prior_families: set,
    reclass_baseline: set,
    live_families_at_k: set,
    live_protocols_at_k: set,
    probe_health: Dict[str, Any],
    evidenced_families_at_k: Optional[set] = None,
) -> bool:
    """Per host:port recheck decision (229-VERIFICATION gap 1, D-20/D-05/D-21).

    Every family that reported the host:port must have a LIVE row there now and be
    rechecked. ``http`` alone may instead be satisfied by positive reclassification:
    a live row whose protocol is in ``_FINGERPRINT_RECLASS_PROTOCOLS`` and whose family
    was not live at the host:port in the detecting scan (``reclass_baseline``).
    An empty family set is never vacuously rechecked.

    229-12 (FIND-11): a live row only counts when at least one live row of that family at
    the host:port also carries the family's evidence field (``evidenced_families_at_k``;
    family health is estate-wide, so a sslyze-fallback TLS row with no
    ``tls_capabilities_json`` is live but proves nothing about this host). ``None`` keeps
    the legacy no-evidence-required behaviour for callers that do not supply it.
    """
    if not prior_families:
        return False
    for fam in prior_families:
        if not probe_family_rechecked(probe_health, fam):
            return False
        if fam in live_families_at_k:
            if (
                evidenced_families_at_k is not None
                and fam not in evidenced_families_at_k
            ):
                return False
            continue
        if fam == "http" and any(
            p in _FINGERPRINT_RECLASS_PROTOCOLS
            and family_for_protocol(p) not in reclass_baseline
            for p in live_protocols_at_k
        ):
            continue
        return False
    return True


def compute_closure(
    db_path: str,
    scan_run_id: str,
    *,
    aliases: Optional[Mapping[str, str]] = None,
) -> Dict[str, int]:
    """Compute two-sided closure for `scan_run_id` against its selected prior scan.

    Only positional inputs are db_path and scan_run_id (D-28) — no caller can supply a
    state. ``aliases`` (keyword-only) is operator config, not state: an old-host ->
    current-host map applied one hop to the PRIOR scan's hosts in memory (Phase 249
    D-05); stored rows are never rewritten.

    Returns a counters dict; every key in `_COUNTER_KEYS` is ALWAYS present (never a
    sparse dict — a missing key is indistinguishable from zero to a downstream reader).

    Advisory bookkeeping layered on already-persisted scan data — this function must
    NEVER be able to fail a scan. Any exception is caught, logged, and reported back as
    zeroed counters (mirrors persist_remediation_snapshot's exception-guard style).
    """
    counters = _zero_counters()
    aliases = validate_alias_map(aliases or {})[0]

    if not db_path or not scan_run_id:
        logger.warning("closure: skipped — missing db_path or scan_run_id")
        return counters

    try:
        with get_session(db_path) as session:
            prior_scan_run_id = select_prior_scan_run_id(
                session, current_scan_run_id=scan_run_id
            )
            if prior_scan_run_id is None:
                counters["refused_no_prior"] = 1
                _record_refusal(session, scan_run_id, "refused_no_prior")
                return counters

            comparable, reason = scans_are_comparable(
                session,
                current_scan_run_id=scan_run_id,
                prior_scan_run_id=prior_scan_run_id,
            )
            if not comparable:
                counters[f"refused_{reason}"] = 1
                _record_refusal(session, scan_run_id, f"refused_{reason}")
                return counters

            current_sig = (
                session.query(ScanScopeSignature)
                .filter(ScanScopeSignature.scan_run_id == scan_run_id)
                .one_or_none()
            )
            probe_health = _load_probe_health(current_sig)

            # D-20: protocol SETS per host:port (a last-row-wins dict misjudged real
            # multi-protocol host:ports). `current_present` answers clause (c) (any row
            # at all); `current_live` answers the live-row guard: a recheck needs a row
            # that is a real asset (not CLOSED/ADVISORY), carries no scan_error, AND
            # has a protocol some probe family classifies. An unclassified row
            # (UNKNOWN from a plaintext-HTTP probe timeout or an SSH banner-read
            # timeout, TCP, FINGERPRINT, ...) is not recheck evidence: clause (d)
            # judges the PRIOR protocol's family scan-wide, so admitting it would
            # let one slow endpoint close whenever its family is healthy elsewhere
            # (229-REVIEW CR-01).
            # `current_asset` keeps every error-free asset protocol (classified or
            # not) for clause (d)'s no-prior-row fallback, so an unclassified
            # protocol there still refuses rather than being filtered away.
            # `current_unclassified` (229-REVIEW iteration-2 CR-01): host:ports
            # with ANY asset row (not CLOSED/ADVISORY) whose protocol no probe
            # family classifies. A probe there failed to classify the service
            # (e.g. the HTTP probe timed out to UNKNOWN beside a healthy SAML or
            # JWT row), so the whole host:port is not rechecked, whatever other
            # classified rows it carries.
            current_present: Dict[Tuple[Any, Any], set] = defaultdict(set)
            current_live: Dict[Tuple[Any, Any], set] = defaultdict(set)
            current_asset: Dict[Tuple[Any, Any], set] = defaultdict(set)
            current_unclassified: set = set()
            # 278-09b D-60: the same three structures WITHOUT the TLS scanner's UNKNOWN / OPEN_NOT_TLS
            # rows, read only by an email finding whose host:port has a conclusive email recheck.
            current_unclassified_other: set = set()
            current_asset_other: Dict[Tuple[Any, Any], set] = defaultdict(set)
            prior_protocols_other: Dict[Tuple[Any, Any], set] = defaultdict(set)
            # 229-VERIFICATION gap 1: `current_failed` = host:ports with a CLOSED row
            # or any asset row carrying scan_error (a probe there failed). ADVISORY
            # rows are deliberately NOT included: they are heterogeneous annotations
            # (JWKS-verify-disabled, broker cleartext, target-unreached), not probe
            # outcomes, and the per-family rule already refuses when the finding's own
            # family has no live row. `current_live_families` is the per-host family
            # set that rule is checked against.
            current_failed: set = set()
            current_live_families: Dict[Tuple[Any, Any], set] = defaultdict(set)
            # 229-12 (FIND-11): families with a live row that ALSO carries that
            # family's evidence field, per host:port.
            current_evidenced_families: Dict[Tuple[Any, Any], set] = defaultdict(set)
            # 277 review D-36: the broker rows per host:port, for the suite verdict.
            current_broker_rows: Dict[Tuple[Any, Any], list] = defaultdict(list)
            # 278 D-19: the email TLS rows per host:port, for the same verdict.
            current_email_rows: Dict[Tuple[Any, Any], list] = defaultdict(list)
            for ep in (
                session.query(CryptoEndpoint)
                .filter(CryptoEndpoint.scan_run_id == scan_run_id)
                .all()
            ):
                # 278 D-27: a spec row is neither a presence, a failure, an unclassified
                # service nor evidence at its host:port.
                if _is_document_row(ep.protocol):
                    continue
                key = (ep.host, ep.port)
                current_present[key].add(ep.protocol)
                if family_for_protocol(ep.protocol) == "broker":
                    current_broker_rows[key].append(ep)
                elif family_for_protocol(ep.protocol) == "email":
                    current_email_rows[key].append(ep)
                # 229-12 (FIND-11 email): email_scanner records a timed-out/refused
                # mail port by keeping its protocol label and setting only
                # tls_blocker_reason (no CLOSED protocol, no scan_error). Surveyed
                # values: email TIMEOUT / CONNECTION_REFUSED (failures) and tls_scanner's
                # categories, which co-occur with scan_error. None marks a successful
                # probe, so a non-empty value is a failed row, with one exception:
                # a post-handshake MTLS_REQUIRED (Phase 238 D-14/D-15/D-31). That row
                # completed the handshake, has a tls_version and no scan_error, so it
                # is an observed, assessed row at both sites below.
                # Phase 238 WR-07: the same predicate both finding pipelines
                # use, so a row that gets findings can also close them.
                _observed_mtls = is_observed_mtls(ep)
                _blocked = (
                    bool(ep.tls_blocker_reason)
                    and not _observed_mtls
                    and ep.protocol not in NON_ASSET_PROTOCOLS
                )
                if ep.protocol == "CLOSED" or _blocked or (
                    ep.protocol not in NON_ASSET_PROTOCOLS
                    and ep.scan_error is not None
                    and not _observed_mtls
                ):
                    current_failed.add(key)
                _expected_not_tls = _is_expected_not_tls_row(ep)
                if (
                    ep.protocol not in NON_ASSET_PROTOCOLS
                    and family_for_protocol(ep.protocol) is None
                ):
                    current_unclassified.add(key)
                    if not _expected_not_tls:
                        current_unclassified_other.add(key)
                if (
                    ep.protocol
                    and ep.protocol not in NON_ASSET_PROTOCOLS
                    and (
                        _observed_mtls
                        or (ep.scan_error is None and not ep.tls_blocker_reason)
                    )
                ):
                    current_asset[key].add(ep.protocol)
                    if not _expected_not_tls:
                        current_asset_other[key].add(ep.protocol)
                    if family_for_protocol(ep.protocol) is not None:
                        current_live[key].add(ep.protocol)
                        _fam = family_for_protocol(ep.protocol)
                        current_live_families[key].add(_fam)
                        if endpoint_has_family_evidence(ep, _fam):
                            current_evidenced_families[key].add(_fam)
            prior_protocols_at: Dict[Tuple[Any, Any], set] = defaultdict(set)
            # Reclassification baseline for a direct (non-carried) row: the families
            # LIVE at the host:port in the adjacent prior (= detecting) scan.
            prior_live_families: Dict[Tuple[Any, Any], set] = defaultdict(set)
            for ep in (
                session.query(CryptoEndpoint)
                .filter(CryptoEndpoint.scan_run_id == prior_scan_run_id)
                .all()
            ):
                if _is_document_row(ep.protocol):  # 278 D-27
                    continue
                prior_protocols_at[(alias_host(ep.host, aliases), ep.port)].add(ep.protocol)
                if not _is_expected_not_tls_row(ep):  # 278-09b D-60
                    prior_protocols_other[(alias_host(ep.host, aliases), ep.port)].add(ep.protocol)
                if (
                    ep.protocol
                    and ep.protocol not in NON_ASSET_PROTOCOLS
                    and ep.scan_error is None
                    and family_for_protocol(ep.protocol) is not None
                ):
                    prior_live_families[(alias_host(ep.host, aliases), ep.port)].add(
                        family_for_protocol(ep.protocol)
                    )
            current_items: Dict[str, RemediationItem] = {
                it.slug: it
                for it in session.query(RemediationItem)
                .filter(RemediationItem.scan_run_id == scan_run_id)
                .all()
            }
            current_fp_rows: Dict[Tuple[Any, Any], RemediationItemFingerprint] = {
                (row.slug, row.finding_fingerprint): row
                for row in session.query(RemediationItemFingerprint)
                .filter(RemediationItemFingerprint.scan_run_id == scan_run_id)
                .all()
            }
            current_fingerprints = set(current_fp_rows.keys())

            # 229-REVIEW CR-02: no RemediationItem and no fingerprint row on the
            # current scan means its remediation snapshot was never written (a
            # successful persist always writes the governance items). Missing
            # current rows must never read as "every prior fingerprint is gone"
            # (clause (e)) - refuse the whole computation instead.
            if not current_items and not current_fp_rows:
                logger.warning(
                    "closure: refused - no remediation snapshot persisted for "
                    "scan_run_id=%s",
                    scan_run_id,
                )
                counters["refused_missing_snapshot"] = 1
                _record_refusal(session, scan_run_id, "refused_missing_snapshot")
                return counters

            prior_rows = (
                session.query(RemediationItemFingerprint)
                .filter(RemediationItemFingerprint.scan_run_id == prior_scan_run_id)
                .all()
            )

            # IN-02: current-scan rows this computation inserts, per slug, so a
            # closed item inserted in the rollup can be linked back to them.
            inserted_rows: Dict[str, list] = defaultdict(list)
            # WR-03: slugs with a row closed by THIS computation, and the
            # detecting scans whose rows a carried closure flipped, per slug.
            closed_slugs: set = set()
            detecting_scans: Dict[str, set] = defaultdict(set)

            def _carry_forward(prior_row: RemediationItemFingerprint) -> None:
                """229-REVIEW WR-03: a refused candidate stays a candidate.

                A refusal is "not verified this scan", not "gone". Without a
                current-scan row the next scan's closure (which reads only its
                adjacent prior scan) would never see this fingerprint again, so it
                could never close and would drop out of every later burndown. Copy
                it onto the current scan as ``not_observed``. Clause (e) makes the
                key absent here; a re-run sees the copy and leaves it alone.
                """
                key = (prior_row.slug, prior_row.finding_fingerprint)
                if key in current_fingerprints:
                    return
                current_fingerprints.add(key)
                cur_item = current_items.get(prior_row.slug)
                carried = RemediationItemFingerprint(
                    remediation_item_id=cur_item.id if cur_item is not None else None,
                    slug=prior_row.slug,
                    scan_run_id=scan_run_id,
                    finding_fingerprint=prior_row.finding_fingerprint,
                    host=prior_row.host,
                    port=prior_row.port,
                    finding_title=prior_row.finding_title,
                    state=_NOT_OBSERVED_STATE,
                    observed_at=datetime.now(timezone.utc),
                )
                session.add(carried)
                inserted_rows[prior_row.slug].append(carried)

            touched_slugs = set()
            for row in prior_rows:
                touched_slugs.add(row.slug)

                # Idempotency: a fingerprint already closed by a prior run of this
                # exact computation stays closed and writes nothing new.
                if row.state == _CLOSED_STATE:
                    counters["unchanged"] += 1
                    continue

                # Clause (e): the fingerprint must be GONE from the current scan.
                # Check the unaliased fingerprint first: an aliased host that is
                # still scanned and still reports the finding is not closed (and
                # closing it would collide with the current scan's own row).
                if (row.slug, row.finding_fingerprint) in current_fingerprints:
                    counters["unchanged"] += 1
                    continue
                aliased_host = alias_host(row.host, aliases)
                aliased_fp = row.finding_fingerprint
                if aliased_host != row.host:
                    aliased_fp = TicketingChannel.compute_fingerprint(
                        {
                            "host": aliased_host,
                            "port": row.port,
                            "title": row.finding_title,
                        }
                    )
                if (row.slug, aliased_fp) in current_fingerprints:
                    counters["unchanged"] += 1
                    continue

                # Phase 278 D-26: neither OpenAPI title is ever closed automatically.
                # Stored rows do not say which spec was read, so no later scan can
                # prove the fact is gone: a clean spec, no spec, a spec that failed to
                # load and a different spec all look alike. It stays open (carried
                # forward as not observed) until a person closes it. Placed before
                # every clause that could fall through to a close.
                if (row.finding_title or "") in OPENAPI_NEVER_CLOSES_TITLES:
                    logger.info(
                        "closure: refused - an OpenAPI finding never closes automatically "
                        "(%s:%s)", row.host, row.port,
                    )
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue

                # Clause (c): a CryptoEndpoint must exist for the CURRENT scan at
                # this row's host:port. Absence alone is never sufficient (the
                # Qualys guardrail).
                endpoint_key = (aliased_host, row.port)
                if endpoint_key not in current_present:
                    counters["refused_absent_endpoint"] += 1
                    _carry_forward(row)
                    continue

                # Clause (c'): a row exists but none is LIVE (timeout/refused CLOSED
                # row, ADVISORY placeholder, scan_error set, or an unclassified
                # protocol such as UNKNOWN) - not a recheck. Nor is a host:port
                # where ANY asset row is unclassified, even beside a classified
                # one (229-REVIEW iteration-2 CR-01).
                live_protocols = current_live.get(endpoint_key, set())
                # 278-09b D-60: for an EMAIL finding whose host:port has a conclusive STARTTLS email
                # row in this scan, the TLS scanner's UNKNOWN / OPEN_NOT_TLS row (current or prior) is
                # the expected answer of a plaintext-first port, not a doubt about the service.
                _ignore_not_tls = _email_row_is_conclusive_recheck(
                    row.finding_title or "", current_email_rows.get(endpoint_key, ())
                )
                _unclassified_here = (
                    current_unclassified_other if _ignore_not_tls else current_unclassified
                )
                # 229-VERIFICATION gap 1: nor is one carrying a CLOSED or scan_error
                # row (a probe there failed), even beside a live co-resident row.
                if (
                    not live_protocols
                    or endpoint_key in _unclassified_here
                    or endpoint_key in current_failed
                ):
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue

                # Clause (d): the probe family(ies) that raised the finding must ALL
                # be rechecked. Families come from the PRIOR scan's protocols at this
                # host:port (D-05); fall back to the current error-free asset ones
                # (classified or not). A protocol with no probe family can never be
                # shown rechecked, so it refuses (never dropped from the set). A
                # NULL/empty prior protocol is unmapped too: it refuses rather than
                # falling through to the current protocols (229-REVIEW WR-05).
                prior_raw = (
                    prior_protocols_other if _ignore_not_tls else prior_protocols_at
                ).get(endpoint_key, set())
                detected = (
                    _detection_row(session, row, scan_run_id)
                    if row.state == _NOT_OBSERVED_STATE
                    else None
                )
                if row.state == _NOT_OBSERVED_STATE:
                    # WR-03: a carried-forward row's adjacent prior scan may not have
                    # observed this host:port, or saw only a co-resident row while
                    # the finding's own probe failed (that is why it was refused
                    # there). ALWAYS union the scan that DETECTED it, so a dropped
                    # family cannot be forgotten (229-VERIFICATION gap 1, D-20).
                    prior_raw = set(prior_raw) | _detection_protocols(
                        session, detected, row, skip_expected_not_tls=_ignore_not_tls
                    )
                if any(not p for p in prior_raw):
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue
                prior_set = {p for p in prior_raw if p not in NON_ASSET_PROTOCOLS}
                # 229-VERIFICATION residual gap (FIND-11): an empty probe-family
                # basis (a legacy-origin carried chain, or a prior scan that saw
                # only non-asset rows here) never falls back to the CURRENT scan's
                # protocols - that would let a co-resident SAML/JWT row stand in for
                # the probe that raised the finding. Refuse and carry forward for a
                # carried row. The direct path (an open/resurfaced row whose prior
                # scan detected it from an asset row here) keeps the fallback: the
                # production writer never persists such a row without that
                # endpoint, and seeded fixtures in test_closure_verification.py
                # rely on it.
                if row.state == _NOT_OBSERVED_STATE and not prior_set:
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue
                # 229-VERIFICATION residual gap 2 (FIND-11): a carried row with NO
                # detecting open/resurfaced row anywhere in its history is a
                # pre-release (D-04) legacy row. Its basis can only come from an
                # intermediate scan (e.g. one that saw just a co-resident SAML/JWT
                # row), never the probe that raised the finding, so it is refused
                # regardless of basis until a re-detection writes a real ``open``
                # row.
                if row.state == _NOT_OBSERVED_STATE and detected is None:
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue
                check_protocols = prior_set or (
                    current_asset_other if _ignore_not_tls else current_asset
                ).get(endpoint_key, live_protocols)
                families = [family_for_protocol(p) for p in check_protocols]
                family_set = set(families)
                # Reclassification baseline = families LIVE at host:port in the
                # DETECTING scan, never the prior/intermediate union (W1): the union
                # only decides which families must be rechecked. A carried row with no
                # detecting row (legacy D-04) uses the full set: the stricter choice.
                if row.state != _NOT_OBSERVED_STATE:
                    reclass_baseline = prior_live_families.get(endpoint_key, set())
                elif detected is not None:
                    reclass_baseline = _live_families_at(
                        session, detected.scan_run_id, row.host, row.port
                    )
                else:
                    reclass_baseline = family_set
                if any(f is None for f in families) or not _host_port_rechecked(
                    family_set,
                    reclass_baseline,
                    current_live_families.get(endpoint_key, set()),
                    live_protocols,
                    probe_health,
                    current_evidenced_families.get(endpoint_key, set()),
                ):
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue

                # 276 D-47/D-48: every realm this finding was seen in must have been
                # read again. Etypes of another realm prove nothing about it.
                # Other findings at this host:port name no etype and are not concerned.
                if (row.finding_title or "").startswith(_KERBEROS_ETYPE_TITLE):
                    lost = _kerberos_realms_pending(
                        session, row, scan_run_id, aliased_host, aliases
                    ) - _kerberos_realms_at(
                        session, scan_run_id, aliased_host, row.port, aliases
                    )
                    if lost:
                        logger.info(
                            "closure: refused - Kerberos realm(s) %r at %s:%s not read "
                            "again since the finding was seen there",
                            sorted(lost), aliased_host, row.port,
                        )
                        counters["refused_probe"] += 1
                        _carry_forward(row)
                        continue

                # 277 review D-36: the broker row stores one suite, so it cannot show
                # that the weak one it replaced is gone. This finding closes only on a
                # complete enumeration of this host:port, in this scan, that found no
                # flagged suite (host aliases as above: the rows are the current host's).
                if (
                    (row.finding_title or "") == _BROKER_WEAK_CIPHER_TITLE
                    and not tls_suite_check_allows_closure(
                        current_broker_rows.get(endpoint_key, ())
                    )
                ):
                    logger.info(
                        "closure: refused - no complete suite enumeration without a "
                        "weak suite at %s:%s in this scan",
                        aliased_host, row.port,
                    )
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue

                # 278 D-19/D-39: the email suite findings close only on a clean verdict of this
                # host:port in this scan. NULL (old row, deadline, fallback) and weak refuse; a port that
                # now answers without STARTTLS has a row with no verdict and refuses too.
                if (
                    (row.finding_title or "") in _EMAIL_SUITE_TITLES
                    and not tls_suite_check_allows_closure(
                        current_email_rows.get(endpoint_key, ()), EMAIL_TLS_FAMILY_LABELS
                    )
                ):
                    logger.info(
                        "closure: refused - no complete suite check without a weak suite at "
                        "%s:%s in this scan",
                        aliased_host, row.port,
                    )
                    counters["refused_probe"] += 1
                    _carry_forward(row)
                    continue

                # All five clauses hold — close it. D-30: a fingerprint whose
                # from_state is RESURFACED_STATE closes to the SAME state
                # ("closed" — no fifth ITEM_STATES member), but the EVENT
                # written is "reclosed" so the earlier regression stays
                # legible in the retained event sequence.
                # 229-REVIEW iteration-2 WR-04: a carried (not_observed) row keeps
                # the lineage of the scan that detected it - if that detection was
                # a resurface, this closure is a reclose. from_state stays the
                # flipped row's own state.
                from_state = row.state
                lineage_state = detected.state if detected is not None else from_state
                row.state = _CLOSED_STATE
                event_type = (
                    "reclosed" if lineage_state == RESURFACED_STATE else "closed"
                )
                _write_closure_event(
                    session,
                    slug=row.slug,
                    finding_fingerprint=row.finding_fingerprint,
                    scan_run_id=scan_run_id,
                    prior_scan_run_id=prior_scan_run_id,
                    event_type=event_type,
                    from_state=from_state,
                    to_state=_CLOSED_STATE,
                    reason=_TWO_SIDED_REASON,
                )
                counters[event_type] += 1
                closed_slugs.add(row.slug)
                # 229-REVIEW iteration-2 WR-03: closing a carried row also flips
                # the row of the scan that DETECTED the finding, so history reads
                # the same as on the direct path (where the adjacent prior row IS
                # the detecting row). Its item is rolled up below.
                if detected is not None:
                    detected.state = _CLOSED_STATE
                    detecting_scans[row.slug].add(detected.scan_run_id)
                # D-03: record the closure on the scan that observed it. Clause (e)
                # guarantees this fingerprint is absent from the current scan, so the
                # (scan_run_id, slug, finding_fingerprint) unique key cannot collide.
                cur_item = current_items.get(row.slug)
                closed_row = RemediationItemFingerprint(
                    remediation_item_id=cur_item.id if cur_item is not None else None,
                    slug=row.slug,
                    scan_run_id=scan_run_id,
                    finding_fingerprint=row.finding_fingerprint,
                    host=row.host,
                    port=row.port,
                    finding_title=row.finding_title,
                    state=_CLOSED_STATE,
                    observed_at=datetime.now(timezone.utc),
                )
                session.add(closed_row)
                inserted_rows[row.slug].append(closed_row)

            # CLOSE-02 (D-29): resurface detection. Evaluated on the CURRENT
            # scan's OWN fingerprint rows (a fresh row exists only when the
            # finding was actually detected again this scan), using the SAME
            # `comparable` verdict already established above (D-31 — no
            # second gate). For each key detected this scan, read the most
            # recently PERSISTED row for that exact (slug, finding_fingerprint)
            # — not the event log (D-29 rejects replaying
            # RemediationClosureEvent as a decision input; the event table is
            # a record, never an input). If that persisted state was
            # "closed", the reappearance is a regression, not a new finding:
            # the CURRENT row becomes RESURFACED_STATE and one "resurfaced"
            # event is appended. Idempotent: a current row already at
            # RESURFACED_STATE or "closed" is left alone on a re-run.
            for (fp_slug, fp_fingerprint), current_row in current_fp_rows.items():
                if current_row.state in (RESURFACED_STATE, _CLOSED_STATE):
                    counters["unchanged"] += 1
                    continue

                latest_prior_row = (
                    session.query(RemediationItemFingerprint)
                    .filter(
                        RemediationItemFingerprint.slug == fp_slug,
                        RemediationItemFingerprint.finding_fingerprint == fp_fingerprint,
                        RemediationItemFingerprint.scan_run_id != scan_run_id,
                    )
                    .order_by(
                        RemediationItemFingerprint.observed_at.desc(),
                        RemediationItemFingerprint.id.desc(),
                    )
                    .first()
                )
                if latest_prior_row is None or latest_prior_row.state != _CLOSED_STATE:
                    continue

                current_row.state = RESURFACED_STATE
                _write_closure_event(
                    session,
                    slug=fp_slug,
                    finding_fingerprint=fp_fingerprint,
                    scan_run_id=scan_run_id,
                    prior_scan_run_id=latest_prior_row.scan_run_id,
                    event_type="resurfaced",
                    from_state=_CLOSED_STATE,
                    to_state=RESURFACED_STATE,
                    reason=_RESURFACE_REASON,
                )
                counters["resurfaced"] += 1

            # D-27: item-level rollup. A RemediationItem becomes closed only when it
            # has at least one constituent fingerprint (at the prior scan) and EVERY
            # one of them is now closed. evidence_only items have zero constituent
            # fingerprints by construction and are correctly never touched here.
            # 229-REVIEW iteration-2 WR-03: the same rule applies to the item of
            # each detecting scan a carried closure flipped a row on, and the
            # current-scan closed item no longer depends on the ADJACENT prior
            # scan having an item (a carried slug often has none there).
            session.flush()
            for slug in touched_slugs:
                item = (
                    session.query(RemediationItem)
                    .filter(
                        RemediationItem.slug == slug,
                        RemediationItem.scan_run_id == prior_scan_run_id,
                    )
                    .one_or_none()
                )
                constituent_states = [
                    r.state
                    for r in prior_rows
                    if r.slug == slug
                ]
                all_closed = bool(constituent_states) and all(
                    s == _CLOSED_STATE for s in constituent_states
                )
                item_flipped = False
                if item is not None and item.state != _CLOSED_STATE and all_closed:
                    item.state = _CLOSED_STATE
                    item_flipped = True

                template = item
                for detect_scan in sorted(detecting_scans.get(slug, ())):
                    detect_item = (
                        session.query(RemediationItem)
                        .filter(
                            RemediationItem.slug == slug,
                            RemediationItem.scan_run_id == detect_scan,
                        )
                        .one_or_none()
                    )
                    if detect_item is None:
                        continue
                    if template is None:
                        template = detect_item
                    if detect_item.state == _CLOSED_STATE:
                        continue
                    detect_states = [
                        r.state
                        for r in session.query(RemediationItemFingerprint)
                        .filter(
                            RemediationItemFingerprint.slug == slug,
                            RemediationItemFingerprint.scan_run_id == detect_scan,
                        )
                        .all()
                    ]
                    if detect_states and all(s == _CLOSED_STATE for s in detect_states):
                        detect_item.state = _CLOSED_STATE
                        item_flipped = True
                if item_flipped:
                    counters["items_closed"] += 1

                # D-03: a current-scan closed item so VEX reads RESOLVED; an
                # existing current item is never flipped. Written only when this
                # computation closed something for the slug (or flipped its item),
                # so a re-run or an already-closed history writes nothing new.
                if (
                    not all_closed
                    or slug in current_items
                    or not (item_flipped or slug in closed_slugs)
                ):
                    continue
                if template is None:
                    template = (
                        session.query(RemediationItem)
                        .filter(
                            RemediationItem.slug == slug,
                            RemediationItem.scan_run_id != scan_run_id,
                        )
                        .order_by(
                            RemediationItem.created_at.desc(),
                            RemediationItem.id.desc(),
                        )
                        .first()
                    )
                if template is None:
                    continue
                closed_item = RemediationItem(
                    slug=slug,
                    scan_run_id=scan_run_id,
                    title=template.title,
                    phase=template.phase,
                    priority=template.priority,
                    constituency=template.constituency,
                    state=_CLOSED_STATE,
                    first_seen_scan_run_id=template.first_seen_scan_run_id,
                    created_at=datetime.now(timezone.utc),
                )
                session.add(closed_item)
                current_items[slug] = closed_item
                # IN-02: link the rows inserted beside it.
                session.flush()
                for inserted in inserted_rows.get(slug, ()):
                    if inserted.remediation_item_id is None:
                        inserted.remediation_item_id = closed_item.id

            # Phase 258 D-10: closure ran comparably; NULL reason_key, committed
            # with the closure rows themselves.
            record_closure_state(session, scan_run_id, None)
            session.commit()
        return counters
    except Exception:  # noqa: BLE001 — must never fail a scan
        # Phase 258 D-10 / RESEARCH Q1: write nothing here. get_session rolls
        # back, so the scan has no scan_closure_state row and the dashboard
        # reads "Closure state was not recorded for this scan." A row built
        # from these zeroed counters would claim a comparability nobody
        # established.
        logger.exception(
            "closure: failed to compute closure for scan_run_id=%s", scan_run_id
        )
        return _zero_counters()


def _record_refusal(session: Any, scan_run_id: str, reason_key: str) -> None:
    """Phase 258 D-10 / A-04: persist a scan-level refusal before returning.

    ``reason_key`` is exactly the counter key compute_closure returns, so the
    dashboard (closure_refusal_from_reason_key) and the report
    (closure_refusal_from_counters) build the same sentence. The early return
    leaves the with-block without the success commit, so commit here.

    258 review WR-02: this write is disclosure bookkeeping only. A failure here
    (e.g. ``database is locked``) is logged and rolled back, and never reaches
    compute_closure's broad except: the caller's refusal counters stay intact,
    so the report still prints the refusal, never a burndown table (D-09).
    """
    try:
        record_closure_state(session, scan_run_id, reason_key)
        session.commit()
    except Exception:  # noqa: BLE001 - disclosure bookkeeping only
        try:
            session.rollback()
        except Exception:  # noqa: BLE001 - nothing more to undo
            pass
        logger.exception(
            "closure: could not persist refusal %s for scan_run_id=%s",
            reason_key, scan_run_id,
        )


def closure_counts(session: Any, *, scan_run_id: str) -> Dict[str, int]:
    """Return state counts for `scan_run_id`'s fingerprint rows, plus `open_like`.

    D-32: this is the SINGLE function that reports `resurfaced` separately AND folds
    it into `open_like` (summed from `OPEN_LIKE_STATES`, never an inline literal) — two
    callers computing "counted as open" and "reported separately" from the same pass
    means they cannot disagree. Every member of `ITEM_STATES` is always present in the
    result, seeded to zero when absent, so a consumer can never mistake "absent" for
    "not applicable" (T-180-31) — this never returns a sparse dict or a single scalar.
    """
    counts: Dict[str, int] = {state: 0 for state in ITEM_STATES}
    rows = (
        session.query(
            RemediationItemFingerprint.state,
            func.count(RemediationItemFingerprint.id),
        )
        .filter(RemediationItemFingerprint.scan_run_id == scan_run_id)
        .group_by(RemediationItemFingerprint.state)
        .all()
    )
    for state, count in rows:
        if state in counts:
            counts[state] = count
    counts["open_like"] = sum(counts[state] for state in OPEN_LIKE_STATES)
    return counts
