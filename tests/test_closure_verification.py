"""Phase 180 Plan 04 (CLOSE-01): the two-sided, machine-observed closure test suite.

Every design tension in this file resolves toward under-claiming. The failure being
prevented is a client attestation claiming remediation that never happened. An item
closes ONLY when BOTH sides hold: (a) the fingerprint was present in a comparable
PRIOR scan, AND (b) the CURRENT scan positively rechecked that item's host:port with a
HEALTHY probe and did not find it. Absence alone is NEVER sufficient — a vanished host,
a curtailed scan, or a shrunk target list must never read as a closure.

Each test below isolates exactly ONE refusal path (D-24: every refusal resolves to
`not_observed` — there is no `refused`/`incomparable`/`unknown` state) so a regression
in this suite names itself precisely: comparability ladder order (D-25), the probe
health gate (T-179's positive-evidence-only rule, TRIAGE-176-03), the absent-endpoint
guardrail (the Qualys precedent CLOSE-01 copies), item-level rollup (D-27), and the
mechanical absence of any human-assert affordance (D-28).

`resurfaced` detection is Plan 05's responsibility, NOT this file's. Pipeline wiring
into run_scan.py is Plan 06's responsibility, NOT this file's.
"""
from __future__ import annotations

import ast
import inspect
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quirk.ticketing.base import TicketingChannel

from quirk.db import get_session, init_db
from quirk.intelligence.remediation_persist import persist_remediation_snapshot
from quirk.models import (
    CryptoEndpoint,
    RemediationClosureEvent,
    RemediationItem,
    RemediationItemFingerprint,
    ScanScopeSignature,
)

PRIOR_SCAN_ID = "scan-prior-0001"
CURRENT_SCAN_ID = "scan-current-0002"
SLUG = "plaintext-http-exposure"
HOST = "10.0.0.5"
PORT = 443
TITLE = "Plaintext HTTP service detected"
FINDING = {
    "host": HOST,
    "port": PORT,
    "title": TITLE,
    "severity": "MEDIUM",
    "recommendation": "Terminate TLS at this endpoint.",
}
# D-07: the fingerprint is the production formula, not a hand-typed literal.
FINGERPRINT = TicketingChannel.compute_fingerprint(dict(FINDING))
PROTOCOL = "TLS"


def _live_current_row(host, port, protocol, scan_run_id, **kw):
    """A current-scan row as production writes a SUCCESSFUL probe: carrying the
    family's evidence field (229-12 FIND-11 requires it for a per-host recheck)."""
    evidence = {
        "TLS": {"tls_capabilities_json": '{"ok": true}'},
        "HTTP": {"service_detail": "HTTP/1.1 200 OK"},
    }.get(protocol, {})
    for k, v in evidence.items():
        kw.setdefault(k, v)
    return CryptoEndpoint(host=host, port=port, protocol=protocol, scan_run_id=scan_run_id, **kw)
HEALTHY_TLS = {"tls": {"status": "healthy", "evidence_field": "tls_capabilities_json", "endpoints_seen": 1, "endpoints_with_evidence": 1}}


# ---------------------------------------------------------------------------
# Reusable fixture helper — every test below varies exactly ONE input.
# ---------------------------------------------------------------------------
def _seed_two_scans(
    tmp_path,
    *,
    include_prior_signature=True,
    include_current_signature=True,
    prior_signature_version="2.0.0",
    prior_target_set_digest="tsd-a",
    prior_digest="digest-a",
    current_signature_version="2.0.0",
    current_target_set_digest="tsd-a",
    current_digest="digest-a",
    current_probe_health=None,
    include_prior_fingerprint=True,
    prior_fingerprint_state="open",
    include_current_endpoint=True,
    include_current_fingerprint=False,
    include_items=False,
    extra_prior_fingerprints=(),
    prior_created_at=None,
):
    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)

    now = datetime.now(timezone.utc)
    p_created = prior_created_at if prior_created_at is not None else (now - timedelta(days=1))

    with get_session(db_path) as session:
        if include_prior_signature:
            session.add(
                ScanScopeSignature(
                    scan_run_id=PRIOR_SCAN_ID,
                    signature_version=prior_signature_version,
                    digest=prior_digest,
                    target_set_digest=prior_target_set_digest,
                    probe_health_json=json.dumps({}),
                    created_at=p_created,
                )
            )
        if include_current_signature:
            session.add(
                ScanScopeSignature(
                    scan_run_id=CURRENT_SCAN_ID,
                    signature_version=current_signature_version,
                    digest=current_digest,
                    target_set_digest=current_target_set_digest,
                    probe_health_json=json.dumps(current_probe_health if current_probe_health is not None else HEALTHY_TLS),
                    created_at=now,
                )
            )

        for extra in extra_prior_fingerprints:
            session.add(RemediationItemFingerprint(**extra))

        if include_current_endpoint:
            session.add(_live_current_row(HOST, PORT, PROTOCOL, CURRENT_SCAN_ID))

        session.commit()

    # D-07: rows come from the production writer (state "open"), never hand-seeded.
    endpoints = [CryptoEndpoint(host=HOST, port=PORT, protocol=PROTOCOL)]
    if include_prior_fingerprint:
        persist_remediation_snapshot(db_path, PRIOR_SCAN_ID, endpoints, [dict(FINDING)])
    if include_current_fingerprint:
        persist_remediation_snapshot(db_path, CURRENT_SCAN_ID, endpoints, [dict(FINDING)])
    else:
        # The current scan's snapshot still runs when the finding is gone (the
        # writer then writes only the not_observed governance items). Without it
        # closure refuses with refused_missing_snapshot (229-REVIEW CR-02).
        persist_remediation_snapshot(db_path, CURRENT_SCAN_ID, endpoints, [])
    with get_session(db_path) as session:
        if not include_items:
            # The writer also writes the item; drop it where a test wants fingerprints only.
            session.query(RemediationItem).filter(
                RemediationItem.scan_run_id == PRIOR_SCAN_ID
            ).delete()
        if prior_fingerprint_state != "open":
            session.query(RemediationItemFingerprint).filter(
                RemediationItemFingerprint.scan_run_id == PRIOR_SCAN_ID,
                RemediationItemFingerprint.finding_fingerprint == FINGERPRINT,
            ).update({"state": prior_fingerprint_state})
        session.commit()

    return db_path


def _persist_clean_snapshot(db_path, scan_run_id):
    """The production writer for a scan in which the finding is gone."""
    persist_remediation_snapshot(
        db_path, scan_run_id, [CryptoEndpoint(host=HOST, port=PORT, protocol=PROTOCOL)], []
    )


def _fp_row(session, *, scan_run_id=PRIOR_SCAN_ID, slug=SLUG, finding_fingerprint=FINGERPRINT):
    return (
        session.query(RemediationItemFingerprint)
        .filter(
            RemediationItemFingerprint.scan_run_id == scan_run_id,
            RemediationItemFingerprint.slug == slug,
            RemediationItemFingerprint.finding_fingerprint == finding_fingerprint,
        )
        .one()
    )


def _events(session, **filters):
    q = session.query(RemediationClosureEvent)
    for key, value in filters.items():
        q = q.filter(getattr(RemediationClosureEvent, key) == value)
    return q.all()


# ---------------------------------------------------------------------------
# The two-sided condition
# ---------------------------------------------------------------------------
def test_two_sided_condition(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_current_fingerprint=False)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 1
    with get_session(db_path) as session:
        row = _fp_row(session)
        assert row.state == "closed"
        events = _events(session, scan_run_id=CURRENT_SCAN_ID, event_type="closed")
        assert len(events) == 1
        assert events[0].prior_scan_run_id == PRIOR_SCAN_ID


def test_unrechecked_never_closes(tmp_path):
    from quirk.intelligence.closure import compute_closure

    for status in ("no_targets", "not_run", "unhealthy"):
        health = {"tls": {"status": status, "evidence_field": "tls_capabilities_json", "endpoints_seen": 0, "endpoints_with_evidence": 0}}
        db_path = _seed_two_scans(tmp_path / status, current_probe_health=health)
        counters = compute_closure(db_path, CURRENT_SCAN_ID)

        assert counters["closed"] == 0
        assert counters["refused_probe"] == 1
        with get_session(db_path) as session:
            row = _fp_row(session)
            assert row.state != "closed"
            assert _events(session, event_type="closed") == []


def test_absent_endpoint_never_closes(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_current_endpoint=False)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 0
    assert counters["refused_absent_endpoint"] == 1
    with get_session(db_path) as session:
        row = _fp_row(session)
        assert row.state != "closed"


def test_digest_mismatch_refuses(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, current_digest="digest-b")
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 0
    assert counters["refused_scope_mismatch"] == 1
    with get_session(db_path) as session:
        assert _events(session) == []


def test_missing_signature_is_not_comparable(tmp_path):
    """A MISSING signature is NOT-COMPARABLE, never comparable-by-default.

    Prior-scan selection is drawn from ScanScopeSignature itself (D-25's key link), so a
    prior scan candidate always HAS a signature by construction. The realistic path to
    this refusal is the CURRENT scan's own signature being absent — e.g. scope-signature
    persistence failed independently of remediation persistence (both are advisory
    bookkeeping that can fail without failing the scan).
    """
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_current_signature=False)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 0
    assert counters["refused_missing_signature"] == 1
    with get_session(db_path) as session:
        assert _events(session) == []


def test_null_target_set_digest_is_not_comparable(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_signature_version="1.0.0",
        prior_target_set_digest=None,
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 0
    # D-25: signature_version_gap is checked BEFORE missing_target_set_digest.
    assert counters["refused_signature_version_gap"] == 1
    assert counters["refused_missing_target_set_digest"] == 0


def test_no_prior_scan_refuses(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    with get_session(db_path) as session:
        session.add(
            ScanScopeSignature(
                scan_run_id=CURRENT_SCAN_ID,
                signature_version="2.0.0",
                digest="digest-a",
                target_set_digest="tsd-a",
                probe_health_json=json.dumps(HEALTHY_TLS),
                created_at=now,
            )
        )
        session.commit()

    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 0
    assert counters["refused_no_prior"] == 1
    with get_session(db_path) as session:
        assert _events(session) == []


def test_prior_scan_selection_orders_by_created_at_desc(tmp_path):
    from quirk.intelligence.closure import select_prior_scan_run_id

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)

    with get_session(db_path) as session:
        session.add(ScanScopeSignature(scan_run_id="oldest", signature_version="2.0.0", digest="d", target_set_digest="t", created_at=now - timedelta(days=10)))
        session.add(ScanScopeSignature(scan_run_id="middle", signature_version="2.0.0", digest="d", target_set_digest="t", created_at=now - timedelta(days=5)))
        session.add(ScanScopeSignature(scan_run_id="latest", signature_version="2.0.0", digest="d", target_set_digest="t", created_at=now - timedelta(days=1)))
        session.add(ScanScopeSignature(scan_run_id="current", signature_version="2.0.0", digest="d", target_set_digest="t", created_at=now))
        session.commit()

        selected = select_prior_scan_run_id(session, current_scan_run_id="current")

    assert selected == "latest"


def test_prior_scan_selection_does_not_use_trends_helper():
    """closure.py's module docstring MUST explain why trends.py's helper is not used
    (T-180-22) — so this checks for actual IMPORT/CALL usage, not the prose mention.
    """
    source = Path("quirk/intelligence/closure.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+quirk\.dashboard", source, re.MULTILINE)
    assert "_list_session_timestamps(" not in source
    assert "list_session_timestamps(" not in source  # D-23
    assert "from quirk.intelligence.trends import list_session_timestamps" not in source
    assert "import quirk.dashboard" not in source
    assert "trends._list_session_timestamps" not in source


def test_item_state_requires_all_fingerprints_closed(tmp_path):
    from quirk.intelligence.closure import compute_closure

    other_fp = "fp-bbbb2222"
    other_host, other_port = "10.0.0.6", 443
    db_path = _seed_two_scans(
        tmp_path,
        include_items=True,
        extra_prior_fingerprints=[
            dict(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=PRIOR_SCAN_ID,
                finding_fingerprint=other_fp,
                host=other_host,
                port=other_port,
                finding_title="Plaintext HTTP service detected",
                state="open",
                observed_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
        ],
    )
    # Second endpoint is still present (and thus still detected) in the current scan.
    with get_session(db_path) as session:
        session.add(CryptoEndpoint(host=other_host, port=other_port, protocol=PROTOCOL, scan_run_id=CURRENT_SCAN_ID))
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=CURRENT_SCAN_ID,
                finding_fingerprint=other_fp,
                host=other_host,
                port=other_port,
                finding_title="Plaintext HTTP service detected",
                state="not_observed",
                observed_at=datetime.now(timezone.utc),
            )
        )
        session.commit()

    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 1  # only the FINGERPRINT constant closes
    assert counters["items_closed"] == 0
    with get_session(db_path) as session:
        item = session.query(RemediationItem).filter_by(slug=SLUG, scan_run_id=PRIOR_SCAN_ID).one()
        assert item.state != "closed"


def test_evidence_only_items_stay_not_observed(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    p_created = now - timedelta(days=1)

    with get_session(db_path) as session:
        session.add(ScanScopeSignature(scan_run_id=PRIOR_SCAN_ID, signature_version="2.0.0", digest="digest-a", target_set_digest="tsd-a", probe_health_json=json.dumps({}), created_at=p_created))
        session.add(ScanScopeSignature(scan_run_id=CURRENT_SCAN_ID, signature_version="2.0.0", digest="digest-a", target_set_digest="tsd-a", probe_health_json=json.dumps(HEALTHY_TLS), created_at=now))
        session.add(
            RemediationItem(
                slug="scan-reliability",
                scan_run_id=PRIOR_SCAN_ID,
                # Deliberately the PRE-RENAME title: this row models history
                # persisted before the item was retitled to "Increase scan
                # coverage". Closure is keyed by `slug` (remediation.py D-01 --
                # rewording a title must not re-key history), so a prior-scan row
                # carrying the old title must still close. Do not "fix" this to
                # match the current title; that would delete the coverage.
                title="Stabilize scan reliability",
                phase="NOW",
                priority=40,
                constituency="evidence_only",
                state="open",
                first_seen_scan_run_id=PRIOR_SCAN_ID,
                created_at=p_created,
            )
        )
        session.commit()

    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["items_closed"] == 0
    with get_session(db_path) as session:
        item = session.query(RemediationItem).filter_by(slug="scan-reliability", scan_run_id=PRIOR_SCAN_ID).one()
        assert item.state != "closed"


def test_compute_closure_is_idempotent(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path)
    first = compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as session:
        first_states = {row.id: row.state for row in session.query(RemediationItemFingerprint).all()}
        first_event_count = session.query(RemediationClosureEvent).count()

    second = compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as session:
        second_states = {row.id: row.state for row in session.query(RemediationItemFingerprint).all()}
        second_event_count = session.query(RemediationClosureEvent).count()

    assert first["closed"] == 1
    assert first_states == second_states
    assert first_event_count == second_event_count == 1
    assert second["closed"] == 0  # already closed — idempotent re-run writes nothing new




# ---------------------------------------------------------------------------
# CLOSE-01 (D-28): no human-assert affordance
# ---------------------------------------------------------------------------
_FORBIDDEN_ARG_RE = re.compile(r"(?i)(force|manual|assert|mark|override).*(clos|remediat)")
_ANY_CLOSE_OPTION_RE = re.compile(r"(?i)clos")
_ADD_ARGUMENT_RE = re.compile(r"add_argument\(\s*([^)]*)\)")


def _strip_comments_and_docstrings(text: str) -> str:
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        lines.append(line)
    return "\n".join(lines)


def _scan_for_add_argument_violations(text: str):
    cleaned = _strip_comments_and_docstrings(text)
    violations = []
    for match in _ADD_ARGUMENT_RE.finditer(cleaned):
        call_args = match.group(1)
        if _FORBIDDEN_ARG_RE.search(call_args) or _ANY_CLOSE_OPTION_RE.search(call_args):
            violations.append(call_args)
    return violations


def test_no_human_assert_closure_affordance_in_cli():
    files = [Path("run_scan.py")]
    cli_dir = Path("quirk/cli")
    if cli_dir.exists():
        files.extend(sorted(cli_dir.rglob("*.py")))

    violations = []
    for f in files:
        if not f.exists():
            continue
        violations.extend(
            f"{f}: {v}" for v in _scan_for_add_argument_violations(f.read_text(encoding="utf-8"))
        )

    assert violations == [], f"human-assert closure affordance found: {violations}"


def test_no_human_assert_closure_key_in_config():
    config_source = _strip_comments_and_docstrings(Path("quirk/config.py").read_text(encoding="utf-8"))
    attr_pattern = re.compile(r"(?i)\b\w*(clos|resurfac)\w*\b")
    hits = attr_pattern.findall(config_source)
    assert hits == [], f"closure/resurface-named attribute found in quirk/config.py: {hits}"

    env_pattern = re.compile(r"(?i)QUIRK_[A-Z0-9_]*CLOS[A-Z0-9_]*")
    env_hits = []
    for f in sorted(Path("quirk").rglob("*.py")):
        text = _strip_comments_and_docstrings(f.read_text(encoding="utf-8"))
        found = env_pattern.findall(text)
        if found:
            env_hits.extend(f"{f}: {h}" for h in found)
    assert env_hits == [], f"closure-named env var found: {env_hits}"


def test_compute_closure_accepts_no_state_argument():
    from quirk.intelligence.closure import compute_closure

    params = list(inspect.signature(compute_closure).parameters.values())
    # Phase 249 D-05: the positional inputs stay (db_path, scan_run_id); the only extra
    # parameter is the keyword-only operator config ``aliases`` -- never state.
    assert tuple(p.name for p in params[:2]) == ("db_path", "scan_run_id")
    assert all(p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD for p in params[:2])
    extras = params[2:]
    assert [p.name for p in extras] == ["aliases"]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in extras)


def test_human_assert_regex_negative_control():
    """A guard that can only pass is not a guard — prove it can fail."""
    fixture_source = (
        'parser.add_argument("--force-closed", dest="force_closed", '
        'help="Manually mark a remediation item as closed")\n'
    )
    violations = _scan_for_add_argument_violations(fixture_source)
    assert violations, "negative control fixture should have tripped the human-assert guard"


# ---------------------------------------------------------------------------
# CLOSE-02 (D-29..D-32): resurfaced
#
# A previously-`closed` fingerprint detected again becomes `resurfaced` — not
# a brand-new finding, not silently folded back into `open`. It can close
# again (a `reclosed` event, state `closed`), and the earlier `resurfaced`
# event row is retained forever (append-only, per test_closure_events.py's
# guard) so "closed once, regressed, closed again" stays legible. A scope
# mismatch refuses resurfacing exactly like it refuses closing — the same
# `scans_are_comparable` gate, never a second one.
# ---------------------------------------------------------------------------


def test_resurfaced_when_previously_closed_item_detected_again(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_fingerprint_state="closed",
        include_current_fingerprint=True,
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["resurfaced"] == 1
    with get_session(db_path) as session:
        current_row = _fp_row(session, scan_run_id=CURRENT_SCAN_ID)
        assert current_row.state == "resurfaced"
        assert current_row.state != "open"
        assert current_row.state != "not_observed"

        # The prior row itself is untouched — it stays a record of the
        # ORIGINAL closure, not silently overwritten.
        prior_row = _fp_row(session, scan_run_id=PRIOR_SCAN_ID)
        assert prior_row.state == "closed"

        events = _events(session, event_type="resurfaced")
        assert len(events) == 1
        assert events[0].from_state == "closed"
        assert events[0].to_state == "resurfaced"
        assert events[0].slug == SLUG
        assert events[0].finding_fingerprint == FINGERPRINT


def test_resurfaced_is_not_a_new_finding(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_fingerprint_state="closed",
        include_current_fingerprint=True,
    )
    compute_closure(db_path, CURRENT_SCAN_ID)

    with get_session(db_path) as session:
        current_row = _fp_row(session, scan_run_id=CURRENT_SCAN_ID)
        prior_row = _fp_row(session, scan_run_id=PRIOR_SCAN_ID)
        # Same fingerprint on both sides — the whole point is it is not re-keyed.
        assert current_row.finding_fingerprint == prior_row.finding_fingerprint == FINGERPRINT


def _seed_signature(session, *, scan_run_id, created_at, digest="digest-resurf", target_set_digest="tsd-resurf", probe_health=None):
    session.add(
        ScanScopeSignature(
            scan_run_id=scan_run_id,
            signature_version="2.0.0",
            digest=digest,
            target_set_digest=target_set_digest,
            probe_health_json=json.dumps(probe_health if probe_health is not None else HEALTHY_TLS),
            created_at=created_at,
        )
    )


def test_resurfaced_can_close_again_and_history_is_retained(tmp_path):
    """CLOSE-02 acceptance test: closed -> resurfaced -> reclosed, with the
    resurfaced event row STILL PRESENT after the reclosure.
    """
    from quirk.intelligence.closure import compute_closure

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    scan1, scan2, scan3, scan4 = "scan-r1", "scan-r2", "scan-r3", "scan-r4"

    # Scan 1: fingerprint detected, open.
    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan1, created_at=now - timedelta(days=4))
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=scan1,
                finding_fingerprint=FINGERPRINT,
                host=HOST,
                port=PORT,
                finding_title="Plaintext HTTP service detected",
                state="open",
                observed_at=now - timedelta(days=4),
            )
        )
        session.commit()

    # Scan 2: rechecked, absent, healthy probe -> closes.
    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan2, created_at=now - timedelta(days=3))
        session.add(_live_current_row(HOST, PORT, PROTOCOL, scan2))
        session.commit()
    _persist_clean_snapshot(db_path, scan2)  # CR-02: the fixed scan's snapshot ran
    counters2 = compute_closure(db_path, scan2)
    assert counters2["closed"] == 1

    # Scan 3: detected again -> resurfaced.
    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan3, created_at=now - timedelta(days=2))
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=scan3,
                finding_fingerprint=FINGERPRINT,
                host=HOST,
                port=PORT,
                finding_title="Plaintext HTTP service detected",
                state="not_observed",
                observed_at=now - timedelta(days=2),
            )
        )
        session.commit()
    counters3 = compute_closure(db_path, scan3)
    assert counters3["resurfaced"] == 1

    with get_session(db_path) as session:
        row3 = _fp_row(session, scan_run_id=scan3)
        assert row3.state == "resurfaced"

    # Scan 4: rechecked with a healthy probe, absent -> recloses.
    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan4, created_at=now - timedelta(days=1))
        session.add(_live_current_row(HOST, PORT, PROTOCOL, scan4))
        session.commit()
    _persist_clean_snapshot(db_path, scan4)  # CR-02: the fixed scan's snapshot ran
    counters4 = compute_closure(db_path, scan4)
    assert counters4["reclosed"] == 1

    with get_session(db_path) as session:
        row3_after = _fp_row(session, scan_run_id=scan3)
        assert row3_after.state == "closed"

        events = (
            session.query(RemediationClosureEvent)
            .filter(
                RemediationClosureEvent.slug == SLUG,
                RemediationClosureEvent.finding_fingerprint == FINGERPRINT,
            )
            .order_by(RemediationClosureEvent.id.asc())
            .all()
        )
        assert [e.event_type for e in events] == ["closed", "resurfaced", "reclosed"]
        # The resurfaced row SURVIVES the later reclosure — never rewritten.
        assert events[1].from_state == "closed"
        assert events[1].to_state == "resurfaced"
        assert events[2].from_state == "resurfaced"
        assert events[2].to_state == "closed"


def test_scope_mismatch_cannot_produce_resurfaced(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_fingerprint_state="closed",
        include_current_fingerprint=True,
        current_digest="digest-mismatch",
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["refused_scope_mismatch"] == 1
    assert counters.get("resurfaced", 0) == 0
    with get_session(db_path) as session:
        current_row = _fp_row(session, scan_run_id=CURRENT_SCAN_ID)
        # D-02: a detected row is "open" whether or not scans are comparable;
        # incomparability only refuses transitions, never downgrades.
        assert current_row.state == "open"
        assert _events(session, event_type="resurfaced") == []


def test_missing_signature_cannot_produce_resurfaced(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_fingerprint_state="closed",
        include_current_fingerprint=True,
        include_current_signature=False,
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["refused_missing_signature"] == 1
    assert counters.get("resurfaced", 0) == 0
    with get_session(db_path) as session:
        assert _events(session, event_type="resurfaced") == []


def test_resurfaced_counted_as_open_reported_separately(tmp_path):
    from quirk.intelligence.closure import closure_counts

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    scan_run_id = "scan-counts-1"

    counts_spec = {"open": 2, "resurfaced": 3, "closed": 4, "not_observed": 1}
    with get_session(db_path) as session:
        i = 0
        for state, n in counts_spec.items():
            for _ in range(n):
                i += 1
                session.add(
                    RemediationItemFingerprint(
                        remediation_item_id=None,
                        slug=SLUG,
                        scan_run_id=scan_run_id,
                        finding_fingerprint=f"fp-count-{i:04d}",
                        host=HOST,
                        port=PORT,
                        finding_title="Plaintext HTTP service detected",
                        state=state,
                        observed_at=now,
                    )
                )
        session.commit()

        result = closure_counts(session, scan_run_id=scan_run_id)

    assert result == {
        "open": 2,
        "resurfaced": 3,
        "closed": 4,
        "not_observed": 1,
        "open_like": 5,
    }


def test_item_progress_unchanged_by_resurfaced(tmp_path):
    from quirk.intelligence.remediation import item_progress

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    scan_run_id = "scan-counts-2"

    counts_spec = {"open": 2, "resurfaced": 3, "closed": 4, "not_observed": 1}
    with get_session(db_path) as session:
        i = 0
        for state, n in counts_spec.items():
            for _ in range(n):
                i += 1
                session.add(
                    RemediationItemFingerprint(
                        remediation_item_id=None,
                        slug=SLUG,
                        scan_run_id=scan_run_id,
                        finding_fingerprint=f"fp-progress-{i:04d}",
                        host=HOST,
                        port=PORT,
                        finding_title="Plaintext HTTP service detected",
                        state=state,
                        observed_at=now,
                    )
                )
        session.commit()

        result = item_progress(session, scan_run_id=scan_run_id, slug=SLUG)

    assert result == (4, 10)


def test_resurface_is_idempotent(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(
        tmp_path,
        prior_fingerprint_state="closed",
        include_current_fingerprint=True,
    )
    first = compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as session:
        first_state = _fp_row(session, scan_run_id=CURRENT_SCAN_ID).state
        first_event_count = session.query(RemediationClosureEvent).filter(
            RemediationClosureEvent.event_type == "resurfaced"
        ).count()

    second = compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as session:
        second_state = _fp_row(session, scan_run_id=CURRENT_SCAN_ID).state
        second_event_count = session.query(RemediationClosureEvent).filter(
            RemediationClosureEvent.event_type == "resurfaced"
        ).count()

    assert first["resurfaced"] == 1
    assert second["resurfaced"] == 0
    assert first_state == second_state == "resurfaced"
    assert first_event_count == second_event_count == 1


# ---------------------------------------------------------------------------
# CLOSE-02 Task 3: durability, "the event table is not a decision input", and
# a scalar-shape guard.
# ---------------------------------------------------------------------------


def test_closure_counts_never_returns_a_scalar(tmp_path):
    from quirk.intelligence.closure import closure_counts
    from quirk.intelligence.remediation import ITEM_STATES

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    scan_run_id = "scan-scalar-shape"

    with get_session(db_path) as session:
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=scan_run_id,
                finding_fingerprint="fp-only-one",
                host=HOST,
                port=PORT,
                finding_title="Plaintext HTTP service detected",
                state="open",
                observed_at=now,
            )
        )
        session.commit()

        result = closure_counts(session, scan_run_id=scan_run_id)

    assert set(result.keys()) == set(ITEM_STATES) | {"open_like"}
    assert result["open"] == 1
    assert result["closed"] == 0
    assert result["resurfaced"] == 0
    assert result["not_observed"] == 0


def test_resurfaced_event_survives_a_database_reopen(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = str(tmp_path / "quirk.db")
    init_db(db_path)
    now = datetime.now(timezone.utc)
    scan1, scan2, scan3, scan4 = "scan-reopen-1", "scan-reopen-2", "scan-reopen-3", "scan-reopen-4"

    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan1, created_at=now - timedelta(days=4))
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=scan1,
                finding_fingerprint=FINGERPRINT,
                host=HOST,
                port=PORT,
                finding_title="Plaintext HTTP service detected",
                state="open",
                observed_at=now - timedelta(days=4),
            )
        )
        session.commit()

    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan2, created_at=now - timedelta(days=3))
        session.add(_live_current_row(HOST, PORT, PROTOCOL, scan2))
        session.commit()
    _persist_clean_snapshot(db_path, scan2)  # CR-02: the fixed scan's snapshot ran
    compute_closure(db_path, scan2)

    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan3, created_at=now - timedelta(days=2))
        session.add(
            RemediationItemFingerprint(
                remediation_item_id=None,
                slug=SLUG,
                scan_run_id=scan3,
                finding_fingerprint=FINGERPRINT,
                host=HOST,
                port=PORT,
                finding_title="Plaintext HTTP service detected",
                state="not_observed",
                observed_at=now - timedelta(days=2),
            )
        )
        session.commit()
    compute_closure(db_path, scan3)

    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=scan4, created_at=now - timedelta(days=1))
        session.add(_live_current_row(HOST, PORT, PROTOCOL, scan4))
        session.commit()
    _persist_clean_snapshot(db_path, scan4)  # CR-02: the fixed scan's snapshot ran
    compute_closure(db_path, scan4)

    # Close every prior session and open a FRESH one — the durability claim is that
    # the history is on disk, not an artifact of an in-memory object graph.
    with get_session(db_path) as session:
        events = (
            session.query(RemediationClosureEvent)
            .filter(
                RemediationClosureEvent.slug == SLUG,
                RemediationClosureEvent.finding_fingerprint == FINGERPRINT,
            )
            .order_by(RemediationClosureEvent.id.asc())
            .all()
        )
        assert [e.event_type for e in events] == ["closed", "resurfaced", "reclosed"]


# ---------------------------------------------------------------------------
# D-29: the event table is a RECORD, never an INPUT to a transition decision.
# ---------------------------------------------------------------------------
def _compute_closure_reads_closure_event_table(source: str) -> bool:
    """AST-walk `source`, return True iff the `compute_closure` function body
    contains a `query(...)` call referencing `RemediationClosureEvent` anywhere
    in its argument chain — an AST walk, not a substring scan, so a docstring's
    prose mention of the model name (as this module's own docstring has) can
    never produce a false positive.
    """
    tree = ast.parse(source)
    target = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "compute_closure":
            target = node
            break
    if target is None:
        return False

    for node in ast.walk(target):
        if isinstance(node, ast.Call):
            func = node.func
            is_query_call = (
                isinstance(func, ast.Attribute) and func.attr == "query"
            )
            if not is_query_call:
                continue
            for arg in node.args:
                for sub in ast.walk(arg):
                    if isinstance(sub, ast.Name) and sub.id == "RemediationClosureEvent":
                        return True
    return False


def test_no_transition_reads_the_event_table():
    source = Path("quirk/intelligence/closure.py").read_text(encoding="utf-8")
    assert not _compute_closure_reads_closure_event_table(source), (
        "compute_closure must decide transitions from persisted fingerprint "
        "state only (D-29) — it must never query RemediationClosureEvent"
    )

    # Negative control: prove the AST walk CAN detect a real violation.
    fixture_source = (
        "def compute_closure(db_path, scan_run_id):\n"
        "    with get_session(db_path) as session:\n"
        "        prior = session.query(RemediationClosureEvent).filter(\n"
        "            RemediationClosureEvent.slug == 'x'\n"
        "        ).all()\n"
        "        return prior\n"
    )
    assert _compute_closure_reads_closure_event_table(fixture_source), (
        "negative control fixture should have tripped the D-29 AST-walk guard"
    )


# ---------------------------------------------------------------------------
# Phase 229 (FIND-11): closure recorded on the observing scan; protocol-set
# clauses (c)/(d) with a live-row guard (D-03/D-05/D-20/D-21).
# ---------------------------------------------------------------------------
def _health(**families):
    """Probe-health blob; each kwarg is family=status."""
    return {
        fam: {"status": status, "evidence_field": "x", "endpoints_seen": 1, "endpoints_with_evidence": 1}
        for fam, status in families.items()
    }


def _scenario(tmp_path, *, prior_protocols=(), current_rows=(), health=None):
    """Two comparable scans; prior/current CryptoEndpoint rows at HOST:PORT.

    current_rows items are (protocol, service_detail, scan_error).
    """
    db_path = _seed_two_scans(
        tmp_path,
        include_current_endpoint=False,
        current_probe_health=health if health is not None else {},
    )
    with get_session(db_path) as session:
        for proto in prior_protocols:
            session.add(CryptoEndpoint(host=HOST, port=PORT, protocol=proto, scan_run_id=PRIOR_SCAN_ID))
        for proto, detail, err in current_rows:
            session.add(
                _live_current_row(
                    HOST, PORT, proto,
                    CURRENT_SCAN_ID, **({"service_detail": detail} if detail is not None else {}),
                    scan_error=err,
                )
            )
        session.commit()
    return db_path


def _counts(db_path):
    with get_session(db_path) as session:
        return (
            session.query(RemediationItemFingerprint).count(),
            session.query(RemediationItem).count(),
            session.query(RemediationClosureEvent).count(),
        )


def _assert_not_closed(db_path, counters):
    assert counters["closed"] == 0
    with get_session(db_path) as session:
        assert _fp_row(session).state != "closed"
        assert _events(session, event_type="closed") == []
        assert (
            session.query(RemediationItemFingerprint)
            .filter_by(scan_run_id=CURRENT_SCAN_ID, state="closed")
            .count()
            == 0
        )


def test_closure_is_recorded_on_the_current_scan(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_items=True)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["closed"] == 1
    with get_session(db_path) as session:
        assert _fp_row(session).state == "closed"
        cur = _fp_row(session, scan_run_id=CURRENT_SCAN_ID)
        assert cur.state == "closed"
        assert (cur.slug, cur.finding_fingerprint, cur.host, cur.port, cur.finding_title) == (
            SLUG, FINGERPRINT, HOST, PORT, TITLE,
        )
        assert len(_events(session, event_type="closed")) == 1


def test_current_item_inserted_closed_when_absent(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_items=True)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)

    assert counters["items_closed"] == 1
    with get_session(db_path) as session:
        assert session.query(RemediationItem).filter_by(slug=SLUG, scan_run_id=PRIOR_SCAN_ID).one().state == "closed"
        cur = session.query(RemediationItem).filter_by(slug=SLUG, scan_run_id=CURRENT_SCAN_ID).one()
        assert cur.state == "closed"


def test_existing_current_item_is_never_flipped(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_items=True)
    with get_session(db_path) as session:
        session.add(
            RemediationItem(
                slug=SLUG, scan_run_id=CURRENT_SCAN_ID, title="Remove plaintext HTTP exposure",
                phase="NOW", priority=10, constituency="fingerprint", state="open",
                first_seen_scan_run_id=PRIOR_SCAN_ID, created_at=datetime.now(timezone.utc),
            )
        )
        session.commit()
    compute_closure(db_path, CURRENT_SCAN_ID)
    with get_session(db_path) as session:
        assert session.query(RemediationItem).filter_by(slug=SLUG, scan_run_id=CURRENT_SCAN_ID).one().state == "open"


def test_closure_rerun_writes_no_new_rows_or_events(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_items=True)
    compute_closure(db_path, CURRENT_SCAN_ID)
    before = _counts(db_path)
    compute_closure(db_path, CURRENT_SCAN_ID)
    assert _counts(db_path) == before


def test_next_scan_treats_inserted_closed_rows_as_unchanged(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _seed_two_scans(tmp_path, include_items=True)
    compute_closure(db_path, CURRENT_SCAN_ID)
    third = "scan-third-0003"
    with get_session(db_path) as session:
        _seed_signature(session, scan_run_id=third, created_at=datetime.now(timezone.utc) + timedelta(days=1), digest="digest-a", target_set_digest="tsd-a")
        session.add(_live_current_row(HOST, PORT, PROTOCOL, third))
        session.commit()
    before = _counts(db_path)
    counters = compute_closure(db_path, third)
    assert counters["closed"] == 0 and counters["reclosed"] == 0
    assert _counts(db_path) == before


@pytest.mark.parametrize(
    "rows",
    [
        [("CLOSED", "TIMEOUT", None)],
        [("ADVISORY", None, None)],
        [("TLS", None, "connection timed out")],
    ],
    ids=["closed-timeout", "advisory-only", "scan-error"],
)
def test_non_live_current_rows_never_close(tmp_path, rows):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(tmp_path, current_rows=rows, health=_health(tls="healthy", http="healthy"))
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)


def test_prior_http_family_decides_when_current_is_tls(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=["HTTP"], current_rows=[("TLS", None, None)],
        health=_health(http="healthy", tls="not_run"),
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["closed"] == 1


def test_all_families_must_be_rechecked(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=["HTTP"], current_rows=[("HTTP", None, None), ("SAML", None, None)],
        health=_health(http="healthy", saml="not_run"),
    )
    # Prior is HTTP only, so the prior-family rule closes on http alone.
    assert compute_closure(db_path, CURRENT_SCAN_ID)["closed"] == 1

    # No prior rows: the fallback uses ALL live current protocols; saml not_run refuses.
    db_path = _scenario(
        tmp_path / "fb", current_rows=[("HTTP", None, None), ("SAML", None, None)],
        health=_health(http="healthy", saml="not_run"),
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)

    # Prior HTTP+SAML with saml not_run is also refused.
    db_path = _scenario(
        tmp_path / "pr", prior_protocols=["HTTP", "SAML"], current_rows=[("HTTP", None, None)],
        health=_health(http="healthy", saml="not_run"),
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)


def test_http_no_targets_is_a_recheck_only_with_a_live_row(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=["HTTP"], current_rows=[("TLS", None, None)],
        health=_health(http="no_targets"),
    )
    assert compute_closure(db_path, CURRENT_SCAN_ID)["closed"] == 1


@pytest.mark.parametrize(
    "prior,current,health",
    [
        (["HTTP", "REST_FUZZ"], [("TLS", None, None)], _health(http="healthy", tls="healthy")),
        ([], [("TLS", None, None), ("REST_FUZZ", None, None)], _health(tls="healthy")),
    ],
    ids=["prior-http-restfuzz", "fallback-tls-restfuzz"],
)
def test_unmapped_protocol_refuses(tmp_path, prior, current, health):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(tmp_path, prior_protocols=prior, current_rows=current, health=health)
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)


@pytest.mark.parametrize("prior", [[None], [None, "HTTP"], [""]], ids=["null", "null-and-http", "empty"])
def test_null_prior_protocol_refuses_not_dropped(tmp_path, prior):
    """229-REVIEW WR-05: a prior row whose protocol was never classified is
    unmapped. It must refuse, not be dropped so the current TLS row's healthy
    family decides (the pre-D-05 behaviour)."""
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=prior, current_rows=[("TLS", None, None)],
        health=_health(http="healthy", tls="healthy"),
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 1
    _assert_not_closed(db_path, counters)


def test_openapi_prior_row_is_ignored_not_unmapped(tmp_path):
    """Phase 278 D-27 (replaces the ``prior-tls-openapi`` case of test_unmapped_protocol_refuses).

    An OPENAPI row is a statement in a document, not an observation of the port, so it no longer
    makes the host:port "unmapped": a TLS finding beside it closes on a healthy TLS recheck as it
    does without the row. (The OpenAPI findings themselves never close: tests/test_openapi_closure_278.py.)
    """
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=["TLS", "OPENAPI"], current_rows=[("TLS", None, None)],
        health=_health(tls="healthy"),
    )
    counters = compute_closure(db_path, CURRENT_SCAN_ID)
    assert counters["refused_probe"] == 0
    assert counters["closed"] == 1


def test_advisory_prior_row_is_ignored_not_unmapped(tmp_path):
    from quirk.intelligence.closure import compute_closure

    db_path = _scenario(
        tmp_path, prior_protocols=["HTTP", "ADVISORY"], current_rows=[("TLS", None, None)],
        health=_health(http="healthy"),
    )
    assert compute_closure(db_path, CURRENT_SCAN_ID)["closed"] == 1


# ---------------------------------------------------------------------------
# Plan 229-12: per-host:port recheck helper and fingerprint pin
# ---------------------------------------------------------------------------
def test_fingerprint_reclass_protocols_pinned_to_fingerprint_source():
    """T-229-12-03: ``_FINGERPRINT_RECLASS_PROTOCOLS`` is re-derived from
    quirk/scanner/fingerprint.py at run time, never trusted as a hand-written list.
    ``fingerprint_service`` emits SSH/TLS/HTTP/UNKNOWN for an open port; the
    reclassification set is that minus HTTP (the finding's own family) and UNKNOWN
    (unclassified).

    Phase 265 D-14 added a REDIS fingerprint. It is excluded here by decision, not by
    drift: run_scan.py turns it into a ``REDIS-PLAIN`` broker row (D-15a), never a row
    whose protocol is ``REDIS``, and Phase 265 does not change closure, so a port that
    moves from plaintext HTTP to Redis still refuses closure as before (ledger row
    261222-closure-http-to-redis-reclassification). Any other new fingerprint protocol
    still turns this red."""
    from quirk.intelligence import closure

    src = Path(inspect.getsourcefile(__import__("quirk.scanner.fingerprint", fromlist=["x"]))).read_text(
        encoding="utf-8")
    emitted = set(re.findall(r'Fingerprint\(\s*True\s*,\s*"([A-Z_]+)"', src))
    assert emitted and "HTTP" in emitted, emitted
    assert "REDIS" in emitted, emitted
    assert emitted - {"HTTP", "UNKNOWN", "REDIS"} == set(closure._FINGERPRINT_RECLASS_PROTOCOLS)


def test_host_port_rechecked_pure_cases():
    """T-229-12-04 (W4): the pure per-host decision. An empty family set is never
    vacuously 'all rechecked'."""
    from quirk.intelligence.closure import _host_port_rechecked

    healthy = {f: {"status": "healthy"} for f in ("http", "tls", "ssh", "saml", "jwt")}
    assert _host_port_rechecked(set(), set(), {"http", "tls", "saml"}, {"HTTP", "TLS", "SAML"}, healthy) is False
    assert _host_port_rechecked({"saml"}, set(), {"saml"}, {"SAML"}, healthy) is True
    assert _host_port_rechecked({"http", "saml"}, set(), {"saml"}, {"SAML"}, healthy) is False
    assert _host_port_rechecked({"http"}, {"http"}, {"tls"}, {"TLS"}, healthy) is True
    assert _host_port_rechecked({"http"}, {"http", "tls"}, {"tls"}, {"TLS"}, healthy) is False


# ---------------------------------------------------------------------------
# Phase 272 CLOSE-04 (D-15/D-17): the enrolled fleet must not decide comparability
# between two identical CLI scans. These run the REAL persist_scope_signature
# (not a hand-seeded digest), so the sensor_set the signature records is the
# one production writes.
# ---------------------------------------------------------------------------
from quirk.intelligence.closure import compute_closure, scans_are_comparable  # noqa: E402


def _fleet_scan(db_path, sid, endpoints):
    """One CLI scan in pipeline order with the real scope-signature writer."""
    from quirk.engine.findings_evaluator import derive_report_findings
    from quirk.intelligence.scope_signature import persist_scope_signature
    from tests.test_closure_state_model_e2e import FAST_TIMINGS
    from tests.test_scan_scope_signature import _cfg

    with get_session(db_path) as s:
        for ep in endpoints:
            ep.scan_run_id = sid
            s.add(ep)
        s.commit()
        for ep in endpoints:
            s.refresh(ep)
        s.expunge_all()
    persist_remediation_snapshot(db_path, sid, endpoints, derive_report_findings(endpoints))
    digest = persist_scope_signature(
        db_path, sid, _cfg(), endpoints, {"timings_sec": FAST_TIMINGS})
    assert digest is not None, "persist_scope_signature swallowed an exception"
    return digest


def _fleet_pair(tmp_path, between):
    """Scan 1 (8 plaintext-HTTP hosts), ``between(db)``, scan 2 (h7 fixed)."""
    from tests.test_closure_state_model_e2e import http_ep, tls_ep

    db = str(tmp_path / "q.db")
    init_db(db)
    d1 = _fleet_scan(db, "fleet-1", [http_ep(i) for i in range(8)])
    between(db)
    d2 = _fleet_scan(
        db, "fleet-2", [tls_ep(i) if i == 7 else http_ep(i) for i in range(8)])
    with get_session(db) as s:
        verdict = scans_are_comparable(
            s, current_scan_run_id="fleet-2", prior_scan_run_id="fleet-1")
    return db, d1, d2, verdict


def _add_sensor(db, sid):
    from quirk.models import Sensor

    with get_session(db) as s:
        s.add(Sensor(sensor_id=sid, segment="seg", engagement="eng",
                     enrolled_at=datetime.now(timezone.utc),
                     expected_cadence_minutes=60))
        s.commit()


def _del_sensor(db, sid):
    from quirk.models import Sensor

    with get_session(db) as s:
        s.query(Sensor).filter(Sensor.sensor_id == sid).delete()
        s.commit()


def test_closure_sensor_enrolled_between_identical_cli_scans(tmp_path):
    """272 D-17(1): a sensor enrolled between two identical CLI scans must not block closure."""
    db, d1, d2, verdict = _fleet_pair(
        tmp_path, lambda db: _add_sensor(db, "11111111-1111-1111-1111-111111111111"))
    assert verdict == (True, "comparable")
    assert d1 == d2
    counters = compute_closure(db, "fleet-2")
    assert counters["closed"] >= 1


def test_closure_sensor_revoked_between_identical_cli_scans(tmp_path):
    """272 D-17(2): a sensor removed between two identical CLI scans must not block closure."""
    from tests.test_closure_state_model_e2e import http_ep, tls_ep

    sid = "22222222-2222-2222-2222-222222222222"
    db = str(tmp_path / "q.db")
    init_db(db)
    _add_sensor(db, sid)
    _fleet_scan(db, "fleet-1", [http_ep(i) for i in range(8)])
    _del_sensor(db, sid)
    _fleet_scan(db, "fleet-2", [tls_ep(i) if i == 7 else http_ep(i) for i in range(8)])
    with get_session(db) as s:
        verdict = scans_are_comparable(
            s, current_scan_run_id="fleet-2", prior_scan_run_id="fleet-1")
    assert verdict == (True, "comparable")
    assert compute_closure(db, "fleet-2")["closed"] >= 1


def test_closure_static_fleet_is_comparable_not_the_regression(tmp_path):
    """272 D-17(3): NOT the regression. A fleet enrolled before both scans and left
    unchanged was comparable before 272 too, so this passes on the parent tree as well;
    it pins that the narrowing did not break the unchanged-fleet case."""
    from tests.test_closure_state_model_e2e import http_ep, tls_ep

    db = str(tmp_path / "q.db")
    init_db(db)
    _add_sensor(db, "33333333-3333-3333-3333-333333333333")
    _fleet_scan(db, "fleet-1", [http_ep(i) for i in range(8)])
    _fleet_scan(db, "fleet-2", [tls_ep(i) if i == 7 else http_ep(i) for i in range(8)])
    with get_session(db) as s:
        verdict = scans_are_comparable(
            s, current_scan_run_id="fleet-2", prior_scan_run_id="fleet-1")
    assert verdict == (True, "comparable")
    assert compute_closure(db, "fleet-2")["closed"] >= 1
