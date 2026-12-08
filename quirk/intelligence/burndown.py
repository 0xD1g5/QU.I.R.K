"""Phase 180 Plan 06 (CLOSE-03): per-deadline burndown aggregation.

Burndown is computed RELATIVE TO A NAMED TARGET DATE — this module returns NO
SCALAR anywhere: one number cannot say "this endpoint's RSA key exchange is
late against its key-establishment deadline while that endpoint's RSA
certificate signature is late against a LATER, separate signature deadline"
simultaneously (see ``PQC_DEADLINES`` in ``quirk/scanner/pqc_deadlines.py``
for the literal dates). That is CLOSE-03's substance.

D-33: this is a SEPARATE module from ``quirk/intelligence/closure.py``.
``closure.py`` WRITES state; this module only READS it. The module with
write authority has no reason to import the deadline catalog, and the
module that reads policy dates has no path to mutate an item's state.

D-36: ``BURNDOWN_BUCKETS`` OVERLAP by design and are NEVER summed. A TLS
endpoint whose cipher suite resolves to ``key_establishment`` AND whose
certificate signature resolves to ``digital_signature`` is late against
BOTH deadlines and is counted in BOTH buckets. ``compute_burndown`` returns
per-bucket counts with NO grand total, NO percentage, and NO scalar
"burndown score" anywhere in its return value — computing one would require
choosing an arbitrary de-duplication rule and would recreate precisely the
single-scalar failure CLOSE-03 exists to correct.

The ONLY algorithm-classification call in this file is
``quirk.scanner.pqc_deadlines.deadline_for_algorithm``, which itself
dispatches through the CBOM classifier's algorithm-to-primitive function.
There is NO parallel
algorithm->date table anywhere in this module — a second hand-maintained
mapping is the exact defect class this milestone has already corrected
three times (three normalizer copies in 178, two alias tables in 178,
``_SLUG_PRIORITY`` in 179).

D-34 — the algorithm evidence read here starts with a matched
``CryptoEndpoint``'s three declared columns: ``cert_pubkey_alg``,
``cert_sig_alg``, ``cipher_suite``. Rejected: importing
``quirk.qramm.evidence_bridge._extract_algorithm_names`` — a private name,
and pulling the QRAMM scoring surface into this module creates exactly the
coupling ADVISORY-01 exists to prevent. Rejected: re-implementing
``quirk/cbom/builder.py``'s per-protocol extraction (JWT/container/cloud blob
parsing) — copying it would be the fourth instance of the
duplicate-extraction defect this milestone keeps correcting. Findings whose
only algorithm evidence lives in such a blob still resolve to ``unmapped``
(an UNDER-claim that D-35 makes visible).

Phase 257 D-21 (SCORE-18) widens the evidence with key-exchange candidates,
CALLING (never copying) the existing readers: TLS 1.2 and below -> the
key-exchange token of ``quirk.cbom.builder._decompose_cipher_suite`` (never
the auth token); TLS 1.3 with no terminal scan error -> the implied classical
group ``_KEX_MAP["ECDHE"]`` (``X25519``; no stored column records the
negotiated group) unless the PQC probe confirmed a hybrid group at the same
host:port; SSH -> the names ``findings_evaluator._ssh_offered_kex`` reads from
ssh-audit. A key-exchange name is a candidate only when the classifier rates
it quantum level 0, so a hybrid/PQC group never counts as an open
key-establishment item. Key exchange that was not observed (no ssh-audit
JSON, an OpenSSL-style suite name the decomposer does not parse) is NEVER
inferred: the fingerprint stays ``unmapped``.

D-35 — ``unmapped`` is a FIRST-CLASS REPORTED bucket, never a silent drop.
A fingerprint whose endpoint algorithms produce no deadline (or whose
endpoint row is entirely absent) lands in ``unmapped`` with ``date: None``.
The key is ALWAYS present in the return value, including when its counts
are all zero — a consumer that sees ``unmapped: {open: 40}`` knows there is
unclassified exposure; a consumer handed a dict that quietly omits those 40
does not.

This module never reaches the quantum-readiness weighting module
(ADVISORY-01, standing across Phases 177-181) and never writes state — it
is READ-ONLY over already-persisted closure/remediation data.

This is REPORT-SHAPED DATA ONLY — no rendering, no CLI, no VEX emission. All
surfacing is Phase 181's responsibility, not this module's.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from quirk.intelligence.remediation import ITEM_STATES, OPEN_LIKE_STATES
from quirk.intelligence.scope_signature import family_for_protocol
from quirk.models import CryptoEndpoint, RemediationItemFingerprint
from quirk.scanner.pqc_deadlines import PQC_DEADLINES, deadline_for_algorithm
from quirk.util.tls_rows import is_pqc_probe_row

logger = logging.getLogger(__name__)

BURNDOWN_MODEL_VERSION = "1.0.0"

# Exactly the two algorithm-class deadlines plus `unmapped`. The
# organisation-scope keys (`nist_subset`, `far_contractor`) are structurally
# unreachable here (D-16) — `deadline_for_algorithm` never returns them.
BURNDOWN_BUCKETS = ("key_establishment", "digital_signature", "unmapped")

_UNMAPPED = "unmapped"

# Phase 257 D-20 / F11: rows that carry no observed algorithm of the service
# (skip advisories, closed ports, error placeholders) are never bucket sources.
_NON_SOURCE_PROTOCOLS = frozenset({"ADVISORY", "CLOSED", "ERROR"})


def _empty_bucket(bucket_name: str) -> Dict[str, Any]:
    """Seed a single bucket's shape — every ITEM_STATES member plus
    `open_like` and `fingerprints`, all zeroed, plus `date`/`standard` read
    from the catalog (never restated as a literal here).
    """
    catalog_entry = PQC_DEADLINES.get(bucket_name)
    bucket: Dict[str, Any] = {
        "date": catalog_entry["date"] if catalog_entry else None,
        "standard": catalog_entry["standard"] if catalog_entry else None,
        "fingerprints": 0,
    }
    for state in ITEM_STATES:
        bucket[state] = 0
    bucket["open_like"] = 0
    return bucket


def _is_classical_kex(name: str) -> bool:
    """True when the classifier rates a key-exchange name quantum level 0.

    Phase 257 D-21: the only direct classifier call in this module. It is a
    FILTER, not a date mapping: the deadline itself still comes from
    ``deadline_for_algorithm`` alone. Without it a hybrid group
    (``X25519MLKEM768``, KEM level 3) would resolve to key_establishment.
    """
    # Function-local, first statement (memory feedback_local_import_shadow_trap).
    from quirk.cbom.classifier import classify_algorithm

    try:
        return classify_algorithm(name)[1] == 0
    except Exception:  # noqa: BLE001 — an unclassifiable name is no candidate
        logger.debug("burndown: classify_algorithm failed for kex=%r", name, exc_info=True)
        return False


def _is_tls13(endpoint: CryptoEndpoint) -> bool:
    version = str(getattr(endpoint, "tls_version", None) or "")
    return version.upper().replace(" ", "").replace("_", ".") in {"TLSV1.3", "TLS1.3"}


def _kex_candidates(endpoint: CryptoEndpoint, hybrid_confirmed: bool) -> list:
    """Phase 257 D-21: key-exchange names observed on ``endpoint``.

    Never inferred: a row whose key exchange was not observed adds nothing.
    """
    # Function-local, first statement: findings_evaluator and cbom.builder
    # import intelligence modules, and this module is imported by
    # routes/scan.py and reports/writer.py (cycle guard, A-04 / C4 pattern).
    from quirk.cbom.builder import _KEX_MAP, _decompose_cipher_suite
    from quirk.engine.findings_evaluator import _ssh_offered_kex, scan_error_is_terminal

    names: list = []
    if (getattr(endpoint, "protocol", None) or "").upper() == "SSH":
        names.extend(_ssh_offered_kex(endpoint) or [])
    elif _is_tls13(endpoint):
        # TLS 1.3 suite names carry no key exchange and no column records the
        # negotiated group (RESEARCH R18). A completed handshake negotiated
        # (EC)DHE; the canonical name, never the literal "ECDHE" (UNKNOWN, F6).
        if not scan_error_is_terminal(endpoint) and not hybrid_confirmed:
            names.append(_KEX_MAP["ECDHE"])
    else:
        kex_values = set(_KEX_MAP.values())
        for token in _decompose_cipher_suite(getattr(endpoint, "cipher_suite", None) or ""):
            # F6: the first kex token only, never the auth RSA token.
            if token in kex_values:
                names.append(token)
                break
    return [name for name in names if _is_classical_kex(name)]


def _resolve_buckets_for_endpoint(
    endpoint: Optional[CryptoEndpoint], hybrid_confirmed: bool = False
) -> list:
    """Return the list of DISTINCT deadline buckets an endpoint's algorithm
    evidence resolves to (D-34's three columns plus Phase 257 D-21's
    key-exchange candidates), or `["unmapped"]` if none resolve / the
    endpoint is absent (D-35). ``hybrid_confirmed`` is True when the PQC
    probe confirmed a hybrid group at this host:port (no implied TLS 1.3
    classical group then).

    A fingerprint may resolve to MORE THAN ONE bucket (D-36) — e.g. an
    endpoint whose cipher_suite is rsa-kex (key_establishment) AND whose
    cert_sig_alg is rsasha256 (digital_signature) belongs to both.
    """
    if endpoint is None:
        return [_UNMAPPED]

    family = None
    try:
        family = family_for_protocol(getattr(endpoint, "protocol", None))
    except Exception:  # noqa: BLE001 — never let a malformed protocol raise
        logger.debug("burndown: family_for_protocol failed for endpoint", exc_info=True)

    candidate_values = [
        getattr(endpoint, "cert_pubkey_alg", None),
        getattr(endpoint, "cert_sig_alg", None),
        getattr(endpoint, "cipher_suite", None),
    ]
    try:
        candidate_values.extend(_kex_candidates(endpoint, hybrid_confirmed))
    except Exception:  # noqa: BLE001 — a malformed row adds no kex candidate
        logger.debug("burndown: kex candidate extraction failed", exc_info=True)

    resolved = set()
    for value in candidate_values:
        if not value:
            continue
        try:
            bucket = deadline_for_algorithm(value, family=family)
        except Exception:  # noqa: BLE001 — a malformed value falls to unmapped
            logger.debug("burndown: deadline_for_algorithm failed for value=%r", value, exc_info=True)
            bucket = None
        if bucket:
            resolved.add(bucket)

    if not resolved:
        return [_UNMAPPED]
    return sorted(resolved)


def compute_burndown(session: Any, *, scan_run_id: str) -> Dict[str, Dict[str, Any]]:
    """Aggregate per-deadline burndown for `scan_run_id`'s fingerprint rows.

    Returns one entry per member of `BURNDOWN_BUCKETS`, ALWAYS present (D-35)
    — the dict is never sparse. Each entry is
    `{"date", "standard", "open", "closed", "not_observed", "resurfaced",
    "open_like", "fingerprints"}`. No other top-level key, and no top-level
    scalar anywhere (D-36) — every value in the returned mapping is itself a
    mapping.

    A fingerprint whose endpoint algorithms resolve to MULTIPLE buckets is
    counted in EVERY one of them (D-36) — bucket counts are never
    de-duplicated across buckets and this function never computes or returns
    a sum/total/percent across buckets.

    Read-only: this function persists nothing (D-33's write/read split) and
    is never called from the scan pipeline itself (D-38 — `run_scan.py`
    calls `compute_closure` only).
    """
    result: Dict[str, Dict[str, Any]] = {
        bucket_name: _empty_bucket(bucket_name) for bucket_name in BURNDOWN_BUCKETS
    }

    # Phase 257 D-20 / RESEARCH F11: the old ``{(host, port): row}`` map was
    # last-row-wins with no ORDER BY, so the PQC probe row (persisted after
    # the TLS row) or a JWT/OIDC row at the same host:443 replaced the real
    # TLS row as the bucket source. Now: probe rows and ADVISORY/CLOSED/ERROR
    # rows are never bucket sources; a host:port's buckets are the UNION over
    # its remaining rows (planner choice, 257-09: a fingerprint at a shared
    # host:port is late against every deadline any real row there evidences).
    # Probe rows only feed the TLS 1.3 hybrid check.
    endpoints_by_key: Dict[tuple, list] = {}
    probe_keys = set()
    for row in (
        session.query(CryptoEndpoint)
        .filter(CryptoEndpoint.scan_run_id == scan_run_id)
        .all()
    ):
        key = (row.host, row.port)
        if is_pqc_probe_row(row):
            probe_keys.add(key)
            continue
        if (getattr(row, "protocol", None) or "").upper() in _NON_SOURCE_PROTOCOLS:
            continue
        endpoints_by_key.setdefault(key, []).append(row)

    fingerprint_rows = (
        session.query(RemediationItemFingerprint)
        .filter(RemediationItemFingerprint.scan_run_id == scan_run_id)
        .all()
    )

    for fp_row in fingerprint_rows:
        key = (fp_row.host, fp_row.port)
        rows = endpoints_by_key.get(key) or [None]
        union = set()
        for endpoint in rows:
            union.update(
                _resolve_buckets_for_endpoint(
                    endpoint, hybrid_confirmed=key in probe_keys
                )
            )
        if len(union) > 1:
            # One real row may resolve while a sibling row is unmapped; the
            # fingerprint is mapped then, so unmapped does not also count it.
            union.discard(_UNMAPPED)
        buckets = sorted(union)

        state = fp_row.state if fp_row.state in ITEM_STATES else None

        for bucket_name in buckets:
            bucket = result[bucket_name]
            bucket["fingerprints"] += 1
            if state is not None:
                bucket[state] += 1
                if state in OPEN_LIKE_STATES:
                    bucket["open_like"] += 1

    return result
