"""quirk.ticketing.base — TicketingChannel ABC + shared orchestration (Phase 104 TICKET-04).

This module is the integration seam that:
  1. Computes the stable fingerprint SHA256(host:port::title) for each finding.
  2. Builds QRAMM evidence text for ticket descriptions.
  3. Orchestrates dedup: find_by_fingerprint -> add_rediscovery_comment or create_issue.
  4. Writes one IntegrationDelivery audit row per finding attempt.

CRITICAL CONSTRAINTS:
  - dispatch_finding MUST NOT raise into callers — failure isolation is absolute.
  - error_summary is ALWAYS safe_str(exc) — never str(exc) or repr(exc) (ISEC-02).
  - Fingerprint formula: SHA256(f"{host}:{port}::{normalize_finding_title(title,
    FINGERPRINT_TITLE_ALIASES)}") — NEVER override compute_fingerprint in
    subclasses (shared contract with Phase 105 ServiceNow). Phase 178 IDENT-01
    added the normalization step; see compute_fingerprint's own docstring for
    the full rationale and the one-time re-key consequence.
  - find_by_fingerprint returns Optional[str] (string key/sys_id), NEVER a Jira
    Issue object — Phase 105 ServiceNow returns a sys_id string, not a Jira type.
  - Credentials MUST NOT appear in logs or error_summary — always safe_str(exc).
"""
from __future__ import annotations

import hashlib
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from quirk.compliance import FINGERPRINT_TITLE_ALIASES, normalize_finding_title
from quirk.models import IntegrationDelivery
from quirk.util.safe_exc import safe_str

logger = logging.getLogger(__name__)


class TicketingChannel(ABC):
    """Shared orchestration layer for all ticketing backends (TICKET-04).

    Subclasses implement ONLY:
      - find_by_fingerprint(fp) -> Optional[str]
      - create_issue_from_finding(finding, fp, evidence) -> str
      - add_rediscovery_comment(issue_key, fp) -> None

    The base class owns: fingerprint, evidence build, dedup logic, audit rows.
    Phase 105 ServiceNow adds servicenow.py only — zero changes to base.py.
    """

    destination: str = "unknown"  # subclasses declare "jira" or "servicenow"

    @abstractmethod
    def find_by_fingerprint(self, fp: str) -> Optional[str]:
        """Return issue key/sys_id string if found, None otherwise."""
        ...

    @abstractmethod
    def create_issue_from_finding(self, finding: dict, fp: str, evidence: str) -> str:
        """Create a new ticket. Returns issue key/sys_id string."""
        ...

    @abstractmethod
    def add_rediscovery_comment(self, issue_key: str, fp: str) -> None:
        """Append a rediscovery note to an existing ticket."""
        ...

    # ------------------------------------------------------------------ #
    # Shared: fingerprint, evidence, dispatch, audit                       #
    # ------------------------------------------------------------------ #

    @staticmethod
    def compute_fingerprint(finding: dict) -> str:
        """SHA256(host:port::normalize_finding_title(title)) hex.

        Formula: ``SHA256(f"{host}:{port}::{title}")`` where ``title`` is
        first passed through ``quirk.compliance.normalize_finding_title``
        using the ``FINGERPRINT_TITLE_ALIASES`` IDENTITY policy table (Phase
        178 IDENT-01). This is NOT the same table used for compliance
        framework mapping (``TITLE_PREFIX_ALIASES``) — the two policies are
        declared separately because they disagree on purpose: compliance
        mapping collapses the two `({name}@{version})` container-library
        titles down to a class, while fingerprinting must NOT, because
        `{name}` is a discriminator between genuinely different findings at
        the same host:port (T-178-01). See
        ``quirk.compliance.FINGERPRINT_TITLE_ALIASES`` for the full policy
        and rationale.

        NOTE: findings-*.json has NO 'protocol' or 'category' keys (verified
        against real output). Formula uses title as category proxy, empty
        protocol. Produces 64-char hex safe as a Jira label.
        Phase 105 inherits this staticmethod — NEVER override in subclasses.

        ONE-TIME RE-KEY: prior to Phase 178, this formula hashed the RAW
        title, so any already-issued ticket whose title now normalizes
        differently no longer matches its old fingerprint. On the ticket
        path that is the five container-image title families, whose
        version-bearing parenthetical normalizes away: "End-of-life ",
        "Severely outdated Python cryptography package (",
        "Outdated Python cryptography package (",
        "Outdated pyOpenSSL package (" and "Outdated libgcrypt (".
        The "Certificate expiring in " alias never fires on the ticket path:
        the CLI finding title is the constant "TLS certificate expiring
        within 30 days", and the day-counting title exists only in the
        dashboard deriver. For each re-keyed family the dedup lookup misses
        exactly ONCE:
        Jira's ``find_by_fingerprint`` (quirk/ticketing/jira.py) matches on
        the fingerprint stored as an issue **label** (``labels: [fp]``,
        queried via ``JQL labels = "<fp>"``), and ServiceNow's
        (quirk/ticketing/servicenow.py) matches on the fingerprint stored in
        the **``correlation_id``** field (queried via
        ``sysparm_query=correlation_id=<fp>``) — neither lookup will find
        the old-fingerprint record, so one duplicate ticket is created.
        After that one miss, the new fingerprint is stable and dedup works
        normally. No migration of already-issued tickets is performed;
        tracker readback/migration is explicitly out of scope per
        REQUIREMENTS.md.

        For findings that carry an ``instance`` (JWKS, SAML, S/MIME, ADCS)
        the ticket path uses ``compute_ticket_fingerprint`` instead; this
        method stays the remediation/closure identity.
        """
        host = str(finding.get("host") or "")
        port = str(finding.get("port") or "")
        title = normalize_finding_title(
            str(finding.get("title") or ""), FINGERPRINT_TITLE_ALIASES
        )
        raw = f"{host}:{port}::{title}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def compute_ticket_fingerprint(finding: dict) -> str:
        """Ticket-path identity: ``compute_fingerprint`` plus ``instance``.

        Used ONLY for the tracker-facing identity (Jira label, ServiceNow
        ``correlation_id``, audit ``finding_hash``). For a finding with no
        ``instance`` (absent, None or empty) it returns
        ``compute_fingerprint(finding)`` unchanged. Otherwise it returns
        ``SHA256(json.dumps([f"{host}:{port}", title, instance]))`` (compact
        separators, UTF-8) with host, port and the normalised title read exactly
        as ``compute_fingerprint`` does. The JSON array keeps the three parts
        apart, so a title containing ``::`` cannot collide with an instance
        (270 review IN-01).

        ``instance`` is set by JWKS, SAML, S/MIME and ADCS findings, which
        share a title across distinct keys/subjects at one host:port.
        ``compute_fingerprint`` stays the remediation/closure identity and is
        deliberately not changed (Phase 270 D-16). Phase 272 consumes this
        function by name; do not rename it.
        """
        inst = str(finding.get("instance") or "")
        if not inst:
            return TicketingChannel.compute_fingerprint(finding)
        host = str(finding.get("host") or "")
        port = str(finding.get("port") or "")
        title = normalize_finding_title(
            str(finding.get("title") or ""), FINGERPRINT_TITLE_ALIASES
        )
        raw = json.dumps(
            [f"{host}:{port}", title, inst], ensure_ascii=False, separators=(",", ":")
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def build_ticket_evidence(finding: dict) -> str:
        """Build evidence string for ticket description (exfiltration whitelist).

        Sources ONLY from whitelisted finding fields:
          title, severity, host, port, description, recommendation, quantum_risk

        NEVER includes: compliance, check_id, raw cert/PEM material.
        Returns a multi-line string for use as the ticket description body.
        """
        lines = [
            f"**Finding:** {finding.get('title', 'Unknown')}",
            f"**Severity:** {finding.get('severity', 'LOW')}",
            f"**Host:** {finding.get('host', '')}:{finding.get('port', '')}",
            "",
            f"**Description:** {finding.get('description', '')}",
            "",
            f"**Recommendation:** {finding.get('recommendation', '')}",
        ]
        qr = finding.get("quantum_risk")
        if qr:
            lines += ["", f"**Quantum Risk:** {qr}"]
        return "\n".join(lines)

    def dispatch_finding(self, finding: dict, db, scan_id: str) -> str:
        """Orchestrate dedup + create/update + audit for one finding.

        Never raises — all failures captured in audit row (NOTIFY-07 pattern).
        Returns the delivery status, ``"ok"`` or ``"failed"``. A failed audit
        commit is logged and does not change the returned status (D-12).
        Commit is always outside the try block (WR-01): the row is committed
        even on delivery failure so the audit record is never lost.

        Commit-deferral note (WR-04): db.commit() is called once per row.
        If that commit fails (e.g. disk full), the row remains in the session
        and will be committed by the next successful per-row commit or by the
        get_session exit commit. If ALL per-row commits fail and the exit commit
        also fails, get_session rolls back all rows and re-raises; ticket_cmd.py
        catches this with a descriptive "audit-row persistence failed" message.
        """
        fp: Optional[str] = None
        status = "ok"
        error_summary: Optional[str] = None

        try:
            # 270 review WR-02: a malformed (non-dict) finding raises here, so
            # the fingerprint and evidence are built inside the try and the
            # finding is audited "failed" instead of aborting the run.
            fp = self.compute_ticket_fingerprint(finding)
            evidence = self.build_ticket_evidence(finding)
            existing_key = self.find_by_fingerprint(fp)
            if existing_key:
                self.add_rediscovery_comment(existing_key, fp)
            else:
                self.create_issue_from_finding(finding, fp, evidence)
        except Exception as exc:
            status = "failed"
            error_summary = safe_str(exc)  # NEVER str(exc) — may contain credentials
            title = (
                finding.get("title", "")
                if isinstance(finding, dict)
                else f"<{type(finding).__name__}>"
            )
            logger.warning(
                "Ticket delivery failed [%s] finding=%r: %s",
                self.destination,
                title,
                error_summary,
            )

        row = IntegrationDelivery(
            scan_id=scan_id,
            finding_hash=fp,            # SHA256 dedup key — TICKET-03 (None if malformed)
            destination=self.destination,
            status=status,
            attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_summary=error_summary,
        )
        db.add(row)
        try:
            db.commit()                 # commit outside try — WR-01 pattern
        except Exception as exc:
            logger.warning("Ticket audit row commit failed: %s", safe_str(exc))
        return status
