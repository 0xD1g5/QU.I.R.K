"""quirk.notify.errors — typed notify-channel outcomes (Phase 270 NOTIFY-10).

``DeliverySkipped`` means a channel deliberately did not send (a missing optional
dependency, an unset webhook env var).  It is NOT a failure and NOT an SSRF
refusal, so it subclasses ``Exception`` and never ``ValueError``.  The dispatcher
audits it as ``skipped`` with ``reason`` instead of ``ok``.

The reason is a fixed string or an env-var NAME, never a secret value.
"""
from __future__ import annotations


class DeliverySkipped(Exception):
    """A channel skipped delivery; ``reason`` says why."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)
