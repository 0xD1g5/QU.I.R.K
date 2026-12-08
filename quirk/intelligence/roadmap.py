from __future__ import annotations

from typing import Any, Dict, List, Mapping, Sequence, Tuple

from quirk.intelligence.scoring import _scored_severity_counts, legacy_tls_count_of

ROADMAP_VERSION = "1.0.0"

_PHASE_ORDER = {"NOW": 0, "NEXT": 1, "LATER": 2}
_TIMEFRAME_BY_PHASE = {"NOW": "0-30 days", "NEXT": "31-90 days", "LATER": "90+ days"}


def _as_int(v: Any) -> int:
    try:
        return int(v)
    except Exception:
        return 0


def _as_float(v: Any) -> float:
    try:
        return float(v)
    except Exception:
        return 0.0


def _driver_reasons(scoring: Mapping[str, Any]) -> List[str]:
    raw = scoring.get("drivers", [])
    if not isinstance(raw, Sequence):
        return []
    reasons: List[str] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        reason = str(item.get("reason", "")).strip()
        if reason:
            reasons.append(reason)
    return reasons


def _driver_hint(reasons: Sequence[str], keywords: Sequence[str]) -> str:
    keys = tuple(k.lower() for k in keywords)
    for reason in reasons:
        low = reason.lower()
        if any(k in low for k in keys):
            return reason
    return ""


def _why(base: str, hint: str) -> str:
    if hint:
        return f"{base} Driver: {hint.rstrip('.')}."
    return base


def _add_candidate(
    items: Dict[str, Dict[str, Any]],
    *,
    phase: str,
    title: str,
    why: str,
    owner_placeholder: str,
    dependencies: Sequence[str],
    priority: int,
) -> None:
    """Merge a candidate into the items dict by title (D-06 / WR-08 Phase 73).

    Merge rule (the previously-undocumented contract):
      - If `title` is not in `items`, the candidate is inserted as-is.
      - If `title` is already in `items`, the existing entry and the new
        candidate are compared via the tuple
        `(_PHASE_ORDER[phase], int(_priority), title)`.
      - The candidate with the LEXICOGRAPHICALLY-LOWER tuple wins and replaces
        the existing entry. Equal tuples preserve the original (strict `<`).

    This is intentional merge accumulator behavior — earlier-phase / higher-
    priority candidates take precedence regardless of insertion order, so
    callers can register candidates in any order without affecting the final
    roadmap shape. See `.planning/audit-2026-05-08/AUDIT-TASKS.md`
    cbom-intel-reports/WR-08 closure (Phase 73) for context.
    """
    existing = items.get(title)
    candidate = {
        "phase": phase,
        "title": title,
        "why": why,
        "owner_placeholder": owner_placeholder,
        "dependencies": list(dependencies),
        "timeframe": _TIMEFRAME_BY_PHASE[phase],
        "_priority": int(priority),
    }
    if existing is None:
        items[title] = candidate
        return
    old_key = (_PHASE_ORDER[existing["phase"]], int(existing["_priority"]), existing["title"])
    new_key = (_PHASE_ORDER[candidate["phase"]], int(candidate["_priority"]), candidate["title"])
    if new_key < old_key:
        items[title] = candidate


def build_phased_roadmap(
    evidence: Mapping[str, Any],
    scoring: Mapping[str, Any],
    *,
    min_items: int = 6,
    max_items: int = 12,
) -> Dict[str, Any]:
    min_items = max(1, int(min_items))
    max_items = max(min_items, int(max_items))

    totals = (
        evidence.get("totals", {})
        if isinstance(evidence.get("totals", {}), Mapping)
        else {}
    )
    protocol_counts = (
        evidence.get("protocol_counts", {})
        if isinstance(evidence.get("protocol_counts", {}), Mapping)
        else {}
    )
    cert_obs = (
        evidence.get("certificate_observations", {})
        if isinstance(evidence.get("certificate_observations", {}), Mapping)
        else {}
    )
    cert_keys = (
        evidence.get("cert_key_type_counts", {})
        if isinstance(evidence.get("cert_key_type_counts", {}), Mapping)
        else {}
    )
    scan_error = (
        evidence.get("scan_error", {})
        if isinstance(evidence.get("scan_error", {}), Mapping)
        else {}
    )
    sev = _scored_severity_counts(evidence)

    endpoints = max(0, _as_int(totals.get("endpoints", 0)))
    unknown_count = max(0, _as_int(protocol_counts.get("UNKNOWN", 0)))
    plaintext_http_count = max(0, _as_int(evidence.get("plaintext_http_count", 0)))
    http_on_tls_count = max(0, _as_int(evidence.get("http_on_tls_port_count", 0)))
    mtls_present = max(0, _as_int(evidence.get("mtls_present_count", 0)))
    expired_count = max(0, _as_int(cert_obs.get("expired_count", 0)))
    expiring_count = max(0, _as_int(cert_obs.get("expiring_count", 0)))
    self_signed_count = max(0, _as_int(cert_obs.get("self_signed_count", 0)))
    high_impact = max(0, _as_int(sev.get("HIGH", 0)) + _as_int(sev.get("CRITICAL", 0)))
    # SCORE-17 (D-19): the trigger reads the legacy-TLS evidence the scorer
    # reads, not the LOW count. Since 255 D-22 a legacy-only endpoint is HIGH,
    # and an unrelated LOW (e.g. legacy cipher suites) is not legacy TLS.
    legacy_tls_count = legacy_tls_count_of(evidence)
    scan_error_rate = max(0.0, min(1.0, _as_float(scan_error.get("rate", 0.0))))
    # 999.113 tail: carry the evidenced count so the item can say how much of the
    # estate was assessed. Since Phase 257 (SCORE-15) `scan_error` counts only
    # scanned assets that yielded no crypto evidence; closed ports and advisory
    # rows are not in it, so this is no longer a closed-port sweep figure.
    #
    # Phase 234 review D-31 (WR-04): scoring 4.0 penalises the scan-error COUNT
    # (D-03, through the count curve); it no longer reads the rate. So the
    # "Increase scan coverage" item triggers on the count, the input the scorer
    # actually reads, the same "fires when the scorer's penalty fires" rule as
    # the PQC certificate item. The rate is kept for the why text only. Under
    # the old `rate >= 0.2` trigger a large estate with a few scan errors lost
    # points with no item and no lift, and a small one got the item.
    scan_error_count = max(0, _as_int(scan_error.get("count", 0)))
    # Phase 257 F4 (SCORE-15 D-12 follow-on): scan_error.count now counts only
    # scanned assets (closed ports and advisory rows are excluded), so both
    # figures in the why text come from assessable_endpoint_count, the same
    # population. totals.endpoints is the fallback only for hand-built dicts
    # without the key.
    assessable_count = max(
        0, _as_int(evidence.get("assessable_endpoint_count", endpoints))
    )
    evidenced_count = max(0, assessable_count - scan_error_count)
    if assessable_count:
        error_pct = round(min(100.0, scan_error_count * 100.0 / assessable_count), 1)
    else:
        error_pct = round(scan_error_rate * 100, 1)
    tls_enum_cov = max(
        0.0,
        min(1.0, _as_float(evidence.get("tls_enum_coverage_ratio", 1.0))),
    )
    rsa_count = max(0, _as_int(cert_keys.get("RSA", 0)))
    ecdsa_count = max(0, _as_int(cert_keys.get("ECDSA", 0)))
    # Phase 234 O-4: the certificate-key item fires exactly when the scorer's
    # key-type penalty fires (scoring.py: classical keys present, or some
    # observed certificates with no determined key type, D-29), so PQC
    # certificate count and certs observed are read with the same coercion the
    # scorer uses.
    pqc_cert_count = max(0, _as_int(cert_keys.get("PQC", 0)))
    certs_observed = max(0, _as_int(cert_obs.get("certs_observed", 0)))

    reasons = _driver_reasons(scoring)
    items: Dict[str, Dict[str, Any]] = {}

    if plaintext_http_count + http_on_tls_count > 0:
        _add_candidate(
            items,
            phase="NOW",
            title="Remove plaintext HTTP exposure",
            why=_why(
                (
                    "Plaintext HTTP signals were observed on "
                    f"{plaintext_http_count + http_on_tls_count} endpoint(s)."
                ),
                _driver_hint(reasons, ("plaintext", "http on tls")),
            ),
            owner_placeholder="[owner: platform-security]",
            dependencies=("Service inventory", "TLS termination standard"),
            priority=10,
        )

    if high_impact > 0:
        _add_candidate(
            items,
            phase="NOW",
            title="Triage high-impact findings",
            why=_why(
                (
                    f"There are {high_impact} high-impact finding(s) requiring "
                    "immediate remediation sequencing."
                ),
                _driver_hint(reasons, ("high-impact", "high severity")),
            ),
            owner_placeholder="[owner: security-operations]",
            dependencies=("Finding ownership map",),
            priority=20,
        )

    if expired_count > 0:
        _add_candidate(
            items,
            phase="NOW",
            title="Replace expired certificates",
            why=_why(
                f"{expired_count} certificate(s) are already expired.",
                _driver_hint(reasons, ("expired certificate",)),
            ),
            owner_placeholder="[owner: pki-team]",
            dependencies=("Certificate inventory", "CA issuance access"),
            priority=30,
        )

    if scan_error_count > 0:
        _add_candidate(
            items,
            phase="NOW",
            title="Increase scan coverage",
            why=_why(
                (
                    f"Only {evidenced_count} of {assessable_count} scanned endpoints "
                    f"({round(100.0 - error_pct, 1)}%) returned crypto "
                    f"evidence; the remaining {error_pct}% failed with a scan "
                    "error. Low assessable coverage weakens evidence quality."
                ),
                _driver_hint(reasons, ("scan error", "visibility blocker")),
            ),
            owner_placeholder="[owner: network-engineering]",
            dependencies=("Scanner connectivity baseline",),
            priority=40,
        )

    if unknown_count > 0:
        _add_candidate(
            items,
            phase="NEXT",
            title="Classify unknown open services",
            why=_why(
                (
                    f"{unknown_count} unknown open service(s) need protocol "
                    "and ownership classification."
                ),
                _driver_hint(reasons, ("unknown service", "unknown open")),
            ),
            owner_placeholder="[owner: asset-management]",
            dependencies=("Service inventory", "CMDB ownership data"),
            priority=50,
        )

    if expiring_count > 0:
        _add_candidate(
            items,
            phase="NEXT",
            title="Renew near-expiry certificates",
            why=_why(
                (
                    f"{expiring_count} certificate(s) are expiring within "
                    "the configured window."
                ),
                _driver_hint(reasons, ("expiring certificate",)),
            ),
            owner_placeholder="[owner: pki-operations]",
            dependencies=("Renewal runbook", "Certificate ownership"),
            priority=60,
        )

    if self_signed_count > 0:
        _add_candidate(
            items,
            phase="NEXT",
            title="Migrate self-signed certificates to managed PKI",
            why=_why(
                f"{self_signed_count} self-signed certificate(s) reduce trust consistency.",
                _driver_hint(reasons, ("self-signed",)),
            ),
            owner_placeholder="[owner: identity-security]",
            dependencies=("Managed PKI policy", "Service migration plan"),
            priority=70,
        )

    if legacy_tls_count > 0:
        _add_candidate(
            items,
            phase="NEXT",
            title="Disable legacy TLS versions",
            why=_why(
                "Legacy TLS usage was detected and should be phased out with exception tracking.",
                _driver_hint(reasons, ("legacy tls",)),
            ),
            owner_placeholder="[owner: platform-architecture]",
            dependencies=("Client compatibility matrix", "Change window approvals"),
            priority=80,
        )

    if tls_enum_cov < 0.85:
        _add_candidate(
            items,
            phase="NEXT",
            title="Increase TLS enumeration coverage",
            why=_why(
                (
                    f"TLS enum coverage is {round(tls_enum_cov * 100, 1)}%, "
                    "limiting modernization prioritization accuracy."
                ),
                _driver_hint(reasons, ("assessment visibility", "tls enum")),
            ),
            owner_placeholder="[owner: security-engineering]",
            dependencies=("Scanner profile tuning",),
            priority=90,
        )

    # Phase 234 O-4: retargeted from the ECDSA-adoption title. Under scoring 4.0
    # every classical certificate key (RSA/ECDSA/EdDSA) is quantum-vulnerable,
    # so recommending ECDSA as an improvement would be wrong advice. The item
    # now recommends PQC/hybrid certificates and fires on the same condition as
    # the scorer's key-type penalty, ECDSA-only estates included. Its slug stays
    # `ecdsa-adoption-planning` (remediation.py, D-01: the slug is identity).
    if rsa_count + ecdsa_count > 0 or certs_observed > pqc_cert_count:
        _add_candidate(
            items,
            phase="LATER",
            title="Plan post-quantum (PQC/hybrid) certificate adoption",
            why=_why(
                (
                    "Certificate keys are classical (RSA/ECDSA/EdDSA) or "
                    "undetermined, and all classical keys are quantum-vulnerable; "
                    "plan migration to ML-DSA or composite (hybrid) certificates "
                    "as CA and client support allows."
                ),
                _driver_hint(
                    reasons,
                    ("quantum-vulnerable certificate", "certificate key types undetermined"),
                ),
            ),
            owner_placeholder="[owner: cryptography-architecture]",
            dependencies=("CA support validation", "Client support matrix"),
            priority=100,
        )

    if mtls_present > 0:
        _add_candidate(
            items,
            phase="LATER",
            title="Standardize mTLS lifecycle operations",
            why=_why(
                (
                    "mTLS signals are present; operationalize issuance, "
                    "rotation, and revocation controls consistently."
                ),
                _driver_hint(reasons, ("mtls",)),
            ),
            owner_placeholder="[owner: identity-platform]",
            dependencies=("Client cert lifecycle policy", "Secrets distribution channel"),
            priority=110,
        )

    # Deterministic baseline items to ensure 6-12 roadmap entries.
    baseline = [
        (
            "NOW",
            "Assign remediation owners and SLAs",
            "Define named owners and SLA targets for each open finding.",
            "[owner: security-program]",
            ("Finding register",),
            900,
        ),
        (
            "NEXT",
            "Automate evidence refresh cadence",
            "Run periodic evidence collection and scoring for trend visibility.",
            "[owner: secops-automation]",
            ("Scheduler setup",),
            910,
        ),
        (
            "LATER",
            "Establish crypto governance review",
            "Adopt recurring governance checkpoints for roadmap status "
            "and exceptions.",
            "[owner: security-leadership]",
            ("Quarterly reporting format",),
            920,
        ),
    ]
    for phase, title, why, owner, deps, priority in baseline:
        if len(items) >= min_items:
            break
        _add_candidate(
            items,
            phase=phase,
            title=title,
            why=why,
            owner_placeholder=owner,
            dependencies=deps,
            priority=priority,
        )

    # closes cbom-intel-reports/IN-05 (Phase 77 D-11) — emit baseline-governance
    # item BOTH when len(items) < min_items AND when no governance item exists,
    # even if min_items has already been satisfied by driver-derived candidates.
    _GOVERNANCE_BASELINE = next(
        (entry for entry in baseline if entry[1] == "Establish crypto governance review"),
        None,
    )
    if _GOVERNANCE_BASELINE is not None:
        gov_phase, gov_title, gov_why, gov_owner, gov_deps, gov_priority = _GOVERNANCE_BASELINE
        if gov_title not in items or len(items) < min_items:
            _add_candidate(
                items,
                phase=gov_phase,
                title=gov_title,
                why=gov_why,
                owner_placeholder=gov_owner,
                dependencies=gov_deps,
                priority=gov_priority,
            )

    sorted_items = sorted(
        items.values(),
        key=lambda x: (
            _PHASE_ORDER.get(x["phase"], 99),
            int(x["_priority"]),
            x["title"],
        ),
    )[:max_items]

    final_items = []
    phase_counts = {"NOW": 0, "NEXT": 0, "LATER": 0}
    for item in sorted_items:
        phase = item["phase"]
        phase_counts[phase] += 1
        final_items.append(
            {
                "phase": phase,
                "title": item["title"],
                "why": item["why"],
                "owner_placeholder": item["owner_placeholder"],
                "dependencies": list(item["dependencies"]),
                "timeframe": item["timeframe"],
            }
        )

    # If no evidence exists, keep deterministic minimum plan shape.
    if endpoints == 0 and len(final_items) < min_items:
        fallback = [
            {
                "phase": "NOW",
                "title": "Collect initial asset scope",
                "why": "No endpoints were observed; establish baseline scope before scoring.",
                "owner_placeholder": "[owner: asset-management]",
                "dependencies": ["Target inventory"],
                "timeframe": _TIMEFRAME_BY_PHASE["NOW"],
            },
            {
                "phase": "NEXT",
                "title": "Run baseline discovery and fingerprinting",
                "why": (
                    "Initial scan evidence is required to compute meaningful "
                    "intelligence outputs."
                ),
                "owner_placeholder": "[owner: security-engineering]",
                "dependencies": ["Collect initial asset scope"],
                "timeframe": _TIMEFRAME_BY_PHASE["NEXT"],
            },
            {
                "phase": "LATER",
                "title": "Establish recurring readiness reporting",
                "why": "Consistent trend reporting is needed once baseline evidence exists.",
                "owner_placeholder": "[owner: security-program]",
                "dependencies": ["Run baseline discovery and fingerprinting"],
                "timeframe": _TIMEFRAME_BY_PHASE["LATER"],
            },
        ]
        for item in fallback:
            if len(final_items) >= min_items:
                break
            if all(existing["title"] != item["title"] for existing in final_items):
                final_items.append(item)
                phase_counts[item["phase"]] += 1

    return {
        "roadmap_version": ROADMAP_VERSION,
        "item_count": len(final_items),
        "phase_counts": phase_counts,
        "items": final_items,
    }
